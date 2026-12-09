"""Find the real header row in a table and map its columns to canonical fields.

Order of attack: exact synonym, then token-subset match, then fuzzy match (all from
config/header_map.yaml). If a table still cannot be mapped, the LLM is asked to map the *columns
only* (never to read the numbers), and the result is validated against the canonical field list.
"""

import difflib
import logging
import re
from dataclasses import dataclass, field

from app import llm
from app.config import load_yaml
from app.extract import Page, Table
from app.normalize import normalize_unit

logger = logging.getLogger(__name__)

UNIT_IN_HEADER = re.compile(r"[\(\[]\s*(mm|in|inch|inches|µm|μm|um|cm|m)\s*[\)\]]", re.IGNORECASE)

# What a header row must contain for a table to count as that document's data table.
REQUIRED = {
    "drawing": lambda f: bool({"characteristic_id", "name"} & f)
    and bool({"spec", "nominal", "lower_limit", "upper_limit"} & f),
    "inspection": lambda f: bool({"characteristic_id", "name"} & f) and bool({"sample", "measured"} & f),
    "pfmea": lambda f: "failure_mode" in f and bool({"severity", "process_step", "effect", "step_no"} & f),
    "control_plan": lambda f: (
        bool({"characteristic", "characteristic_ref"} & f)
        and bool({"technique", "frequency", "specification", "control_method", "reaction_plan"} & f)
    ),
    "process_flow": lambda f: "description" in f and "step_no" in f,
}


# Single words too generic to identify a column when they merely appear inside a longer header.
AMBIGUOUS_WORDS = {"no", "s", "o", "d", "sc", "size", "type", "step", "tol", "min", "max", "sample", "class",
                   "result", "spec", "feature", "item", "part", "process", "special"}  # fmt: skip


def norm_header(text: str) -> str:
    """Lower-case, strip punctuation and unit brackets: 'Failure Mode (FM)' -> 'failure mode fm'."""
    s = UNIT_IN_HEADER.sub(" ", text.lower())
    s = re.sub(r"[^a-z0-9+\-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class ColumnMap:
    header_row: int
    cols: dict[int, str] = field(default_factory=dict)  # column index -> canonical field
    scores: dict[int, float] = field(default_factory=dict)
    samples: dict[int, str] = field(default_factory=dict)  # column index -> sample label (wide layout)
    units: dict[int, str] = field(default_factory=dict)  # unit found in header brackets
    method: str = "table"
    alts: dict[str, list[tuple[float, int]]] = field(default_factory=dict)  # runner-up columns per field

    @property
    def fields(self) -> set[str]:
        return set(self.cols.values()) | ({"sample"} if self.samples else set())

    @property
    def confidence(self) -> float:
        vals = list(self.scores.values())
        return round(min(0.97, sum(vals) / len(vals)), 2) if vals else 0.0

    def col(self, name: str) -> int | None:
        for idx, canon in self.cols.items():
            if canon == name:
                return idx
        return None


def match_header(text: str, canon: dict[str, list[str]]) -> tuple[str, float] | None:
    """Best canonical field for one header cell, with a score in [0, 1]."""
    h = norm_header(text)
    if not h:
        return None
    best: tuple[str, float] | None = None
    h_tokens = set(h.split())
    for name, synonyms in canon.items():
        for syn in synonyms:
            s = norm_header(syn)
            if not s:
                continue
            if s == h:
                score = 1.0
            elif len(s.split()) >= 2 and set(s.split()) <= h_tokens:
                score = 0.7 + 0.2 * len(s.split()) / len(h_tokens)
            elif s in h_tokens and len(h_tokens) <= 3 and s not in AMBIGUOUS_WORDS:
                score = 0.65  # one distinctive word inside a short header ("Feature Description")
            else:
                ratio = difflib.SequenceMatcher(None, s, h).ratio()
                score = ratio * 0.85 if ratio >= 0.85 else 0.0
            if score > (best[1] if best else 0.0):
                best = (name, score)
    return best


def _map_row(row: list[str], kind: str, cfg: dict) -> ColumnMap:
    cm = ColumnMap(header_row=-1)
    canon = cfg["tables"][kind]
    sample_res = [re.compile(p, re.IGNORECASE) for p in cfg["sample_column_patterns"]]
    candidates: dict[str, list[tuple[float, int]]] = {}
    for idx, cell in enumerate(row):
        if not cell.strip():
            continue
        if kind == "inspection" and any(r.match(cell.strip()) for r in sample_res):
            cm.samples[idx] = cell.strip()
            continue
        m = match_header(cell, canon)
        if m and m[1] >= cfg["min_header_score"]:
            candidates.setdefault(m[0], []).append((m[1], idx))
        u = UNIT_IN_HEADER.search(cell)
        if u:
            cm.units[idx] = u.group(1)
    for name, found in candidates.items():
        found.sort(key=lambda t: (-t[0], t[1]))  # best score, then leftmost
        score, idx = found[0]
        cm.cols[idx] = name
        cm.scores[idx] = score
        cm.alts[name] = found[1:]
    for idx in cm.samples:
        cm.scores[idx] = 0.95
    return cm


def find_column_map(table: Table, kind: str) -> ColumnMap | None:
    """Scan the top rows for the header row that maps the most columns. None if no row qualifies."""
    cfg = load_yaml("header_map")
    best: ColumnMap | None = None
    best_total = 0.0
    for i, row in enumerate(table[: cfg["header_scan_rows"]]):
        cm = _map_row(row, kind, cfg)
        cm.header_row = i
        if len(cm.cols) + (1 if cm.samples else 0) < cfg["min_table_columns"]:
            continue
        if not REQUIRED[kind](cm.fields):
            continue
        total = sum(cm.scores.values())
        if total > best_total:
            best, best_total = cm, total
    if best is not None:
        _numeric_operation_is_step_no(best, table)
        _ratings_must_be_numbers(best, table)
    return best


_STEP_VALUE = re.compile(r"^(?:op|opn|step|seq|operation)?\s*[-.#]?\s*\d{1,4}$", re.IGNORECASE)


def _numeric_operation_is_step_no(cm: ColumnMap, table: Table) -> None:
    """A column headed 'Operation' / 'Process' that holds only numbers is a step number, not a name.

    The real name column (a runner-up for process_step) then takes the process_step role.
    """
    if "step_no" in cm.fields or "process_step" not in cm.fields:
        return
    idx = cm.col("process_step")
    below = table[cm.header_row + 1 : cm.header_row + 12]
    body = [r[idx].strip() for r in below if idx < len(r) and r[idx].strip()]
    if len(body) < 3 or not all(_STEP_VALUE.match(v) for v in body):
        return
    cm.cols[idx] = "step_no"
    for sc, alt in cm.alts.get("process_step", []):
        if alt not in cm.cols:
            cm.cols[alt], cm.scores[alt] = "process_step", sc
            break


_RATING_VALUE = re.compile(r"^\d{1,2}$")
RATING_FIELDS = ("severity", "occurrence", "detection")


def _body(cm: ColumnMap, table: Table, idx: int, n: int = 12) -> list[str]:
    below = table[cm.header_row + 1 : cm.header_row + 1 + n]
    return [r[idx].strip() for r in below if idx < len(r) and r[idx].strip()]


def _is_rating_column(cm: ColumnMap, table: Table, idx: int) -> bool:
    body = _body(cm, table, idx)
    return len(body) >= 2 and sum(bool(_RATING_VALUE.match(v)) for v in body) / len(body) >= 0.8


def _ratings_must_be_numbers(cm: ColumnMap, table: Table) -> None:
    """Severity / occurrence / detection columns must hold 1-10 ratings, checked on the cell contents.

    'Current Detection' (control text) and 'Detection Rating' (number) both contain the word
    'detection'. If the column picked for a rating holds text, a runner-up column that holds numbers
    takes the rating role, and a text column under a 'detection' header becomes the detection control.
    A rating column with no numeric alternative is dropped (left empty) rather than read as garbage.
    """
    for name in RATING_FIELDS:
        idx = cm.col(name)
        if idx is None or _is_rating_column(cm, table, idx):
            continue
        score = cm.scores.pop(idx)
        del cm.cols[idx]
        if name == "detection" and "detection_controls" not in cm.fields:
            cm.cols[idx], cm.scores[idx] = "detection_controls", score
        for sc, alt in cm.alts.get(name, []):
            if alt not in cm.cols and _is_rating_column(cm, table, alt):
                cm.cols[alt], cm.scores[alt] = name, sc
                break


def llm_column_map(table: Table, kind: str, require_complete: bool = True) -> ColumnMap | None:
    """Ask the LLM to map columns only. Output is validated; numbers are never read by the LLM."""
    cfg = load_yaml("header_map")
    prompts = load_yaml("prompts")
    canon = list(cfg["tables"][kind]) + (["sample"] if kind == "inspection" else [])
    rows = "\n".join(f"{i}: {row}" for i, row in enumerate(table[:8]))
    label = kind.replace("_", " ")
    prompt = prompts["column_map"].format(doc_label=label, fields=", ".join(canon), rows=rows)
    try:
        data = llm.extract_json(prompt, prompts["column_map_schema"].format(), system=prompts["system"])
        header_row = int(data["header_row"])
        cm = ColumnMap(header_row=header_row, method="llm")
        for key, name in data["columns"].items():
            idx = int(key)
            if name == "sample":
                cm.samples[idx] = table[header_row][idx].strip()
            elif name in canon:
                cm.cols[idx] = name
            else:
                continue
            cm.scores[idx] = 0.6
        if kind == "inspection" and "measured" in cm.fields and cm.samples:
            # Long layout (one value column): a column the model called "sample" holds sample numbers,
            # never measurements. Treat it as the sample reference, or drop it if that role is taken.
            for idx in sorted(cm.samples):
                if "sample_ref" not in cm.fields:
                    cm.cols[idx] = "sample_ref"
                else:
                    cm.scores.pop(idx, None)
            cm.samples = {}
        for idx, cell in enumerate(table[header_row]):
            u = UNIT_IN_HEADER.search(cell)
            if u:
                cm.units[idx] = u.group(1)
    except Exception as exc:  # noqa: BLE001 - any LLM/parse failure just means "no mapping"
        logger.warning("LLM column mapping failed: %s", exc)
        return None
    return cm if (not require_complete or REQUIRED[kind](cm.fields)) else None


@dataclass
class MappedTable:
    page: int
    cmap: ColumnMap
    rows: Table  # data rows only (below the header)


def collect_tables(pages: list[Page], kind: str, use_llm: bool) -> list[MappedTable]:
    """All data tables of this kind. A table on a later page without a header continues the last one."""
    out: list[MappedTable] = []
    last: ColumnMap | None = None
    for page in pages:
        for table in page.tables:
            cm = find_column_map(table, kind)
            if cm is None and use_llm and len(table) >= 3:
                cm = llm_column_map(table, kind)
            elif cm is not None and use_llm and _unmapped_headers(cm, table):
                _fill_unmapped_with_llm(cm, table, kind)
            if cm is not None:
                out.append(MappedTable(page.page, cm, table[cm.header_row + 1 :]))
                last = cm
            elif last is not None and table and max(len(r) for r in table) == _width(last):
                out.append(MappedTable(page.page, last, table))  # continuation, header not repeated
    return out


def _unmapped_headers(cm: ColumnMap, table: Table) -> list[int]:
    header = table[cm.header_row]
    return [i for i, c in enumerate(header) if c.strip() and i not in cm.cols and i not in cm.samples]


def _fill_unmapped_with_llm(cm: ColumnMap, table: Table, kind: str) -> None:
    """Rules mapped the table but left some header cells unknown: let the LLM name only those columns.

    Columns the rules mapped are never changed, and a field the rules already found is not added twice.
    """
    extra = llm_column_map(table, kind, require_complete=False)
    if extra is None or extra.header_row != cm.header_row:
        return
    for idx in _unmapped_headers(cm, table):
        name = extra.cols.get(idx)
        if name and name not in cm.fields:
            cm.cols[idx], cm.scores[idx] = name, extra.scores.get(idx, 0.6)


def _width(cm: ColumnMap) -> int:
    return max([*cm.cols, *cm.samples], default=-1) + 1


# --- cell helpers shared by the row builders -----------------------------------------------------


def cell(row: list[str], cm: ColumnMap, name: str) -> str | None:
    """Stripped text of the column mapped to `name`, or None when absent/blank."""
    idx = cm.col(name)
    if idx is None or idx >= len(row):
        return None
    return row[idx].strip() or None


def unit_for(cm: ColumnMap, row: list[str]) -> tuple[str | None, str | None]:
    """(normalised unit, raw unit) from the unit column, else from a header like 'Measured (mm)'."""
    raw = cell(row, cm, "unit")
    if raw is None and cm.units:
        raw = next(iter(cm.units.values()))
    return normalize_unit(raw), raw


def is_data_row(row: list[str], cm: ColumnMap) -> bool:
    """False for blank rows, one-cell section titles and header rows repeated on later pages."""
    if sum(1 for c in row if c.strip()) < 2:
        return False
    repeated = sum(
        1
        for idx, name in cm.cols.items()
        if idx < len(row) and row[idx].strip().lower() in {name.replace("_", " "), name}
    )
    return repeated < 2
