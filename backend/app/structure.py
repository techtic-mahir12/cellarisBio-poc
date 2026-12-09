"""Step 4 and 5: turn extracted pages into the structured JSON of schemas.py, then normalise.

Header fields: regex on "Label: value" / "Label | value" first, LLM fallback second (and the LLM
answer must literally appear in the text, otherwise it is discarded). Tables: header-synonym mapping
(tables.py), numbers parsed by Python. Nothing is filled in when it is missing.
"""

import logging
import re

from app import llm
from app.config import load_yaml
from app.extract import Extracted
from app.normalize import (
    normalize_char_id,
    normalize_material,
    normalize_part_number,
    normalize_revision,
    normalize_step_no,
    normalize_unit,
    parse_decimal,
    parse_int,
    parse_special,
)
from app.schemas import (
    Classification,
    ControlPlanRow,
    DocType,
    DocumentResult,
    HeaderField,
    InspectionChar,
    MaterialProperty,
    PfmeaRow,
    ProcessStep,
    Sample,
    SpecialChar,
)
from app.structure_drawing import build_drawing_chars, drawing_from_json_spec
from app.tables import ColumnMap, MappedTable, collect_tables, is_data_row, unit_for
from app.tables import cell as _get

logger = logging.getLogger(__name__)

_NORMALIZERS = {
    "part_number": normalize_part_number,
    "revision": normalize_revision,
    "material": normalize_material,
    "supplier": lambda v: re.sub(r"\s+", " ", v.strip().upper()) if v else None,
}
_WANTED_FIELDS = {
    DocType.ENGINEERING_DRAWING: ["part_number", "revision", "material", "supplier"],
    DocType.MATERIAL_TEST_REPORT: ["part_number", "revision", "material", "supplier"],
}
_DEFAULT_FIELDS = ["part_number", "revision", "supplier"]


# --- header fields -----------------------------------------------------------------------------


def _label_regex(labels: list[str]) -> re.Pattern:
    alts = "|".join(re.escape(lbl) for lbl in sorted(labels, key=len, reverse=True))
    return re.compile(
        rf"(?<![A-Za-z])(?:{alts})(?![A-Za-z])\.?\s*(?:[:|]|\s-\s)\s*([^|\n]+?)\s*(?=\s{{2,}}|\s\|\s|\||$)",
        re.IGNORECASE | re.MULTILINE,
    )


def regex_header_field(ex: Extracted, name: str, source: str) -> HeaderField | None:
    """Find 'Part Number: X' style fields. Returns the first hit in page order."""
    labels = load_yaml("header_map")["fields"][name]
    pattern = _label_regex(labels)
    for page in ex.pages:
        for m in pattern.finditer(page.text):
            value = m.group(1).strip().strip(":|").strip()
            if not value or len(value) > 80 or (name == "part_number" and not re.search(r"\d", value)):
                continue
            return HeaderField(
                source_document=source,
                source_page=page.page,
                confidence=0.9,
                method="regex",
                value=value,
                normalized=_NORMALIZERS[name](value),
            )
    return None


def llm_header_fields(ex: Extracted, names: list[str], source: str) -> dict[str, HeaderField]:
    """LLM fallback for missing header fields. Answers not found verbatim in the text are dropped."""
    prompts = load_yaml("prompts")
    cfg = load_yaml("classification")
    text = ex.full_text[: cfg["llm_text_chars"]]
    try:
        data = llm.extract_json(
            prompts["header_fields"].format(text=text),
            prompts["header_fields_schema"].format(),
            system=prompts["system"],
        )
    except Exception as exc:  # noqa: BLE001 - LLM unavailable or malformed answer
        logger.warning("LLM header extraction failed for %s: %s", ex.filename, exc)
        return {}
    squashed = re.sub(r"\s+", " ", text).lower()
    found: dict[str, HeaderField] = {}
    for name in names:
        value = data.get(name)
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()
        if re.sub(r"\s+", " ", value).lower() not in squashed:
            continue  # not literally in the document: do not accept
        page = next((p.page for p in ex.pages if value.lower() in p.text.lower()), None)
        found[name] = HeaderField(
            source_document=source,
            source_page=page,
            confidence=0.7,
            method="llm",
            value=value,
            normalized=_NORMALIZERS[name](value),
        )
    return found


def extract_header_fields(ex: Extracted, doc_type: DocType, use_llm: bool) -> dict[str, HeaderField | None]:
    names = _WANTED_FIELDS.get(doc_type, _DEFAULT_FIELDS)
    fields: dict[str, HeaderField | None] = {n: regex_header_field(ex, n, ex.filename) for n in names}
    missing = [n for n in names if fields[n] is None and n != "supplier"]
    if missing and use_llm:
        for name, hf in llm_header_fields(ex, missing, ex.filename).items():
            fields[name] = hf
    return fields


# --- inspection --------------------------------------------------------------------------------


def build_inspection_chars(ex: Extracted, tables: list[MappedTable]) -> list[InspectionChar]:
    """Wide layout (one column per sample) and long layout (one row per sample), every sample kept."""
    chars: dict[str, InspectionChar] = {}
    for mt in tables:
        cm = mt.cmap
        for row in mt.rows:
            if not is_data_row(row, cm):
                continue
            cid, name = _get(row, cm, "characteristic_id"), _get(row, cm, "name")
            if not cid and not name:
                continue
            key = normalize_char_id(cid) or (name or "").lower()
            unit, unit_raw = unit_for(cm, row)
            ch = chars.get(key)
            if ch is None:
                ch = InspectionChar(
                    source_document=ex.filename, source_page=mt.page, confidence=cm.confidence,
                    method="llm" if cm.method == "llm" else "table",
                    characteristic_id=cid, characteristic_id_norm=normalize_char_id(cid), name=name,
                    unit=unit, unit_raw=unit_raw, reported_spec=_get(row, cm, "spec"),
                )  # fmt: skip
                chars[key] = ch
            if cm.samples:
                for idx, label in cm.samples.items():
                    raw = row[idx].strip() if idx < len(row) else ""
                    ch.samples.append(_sample(raw, label, mt.page, ch))
            else:
                raw = _get(row, cm, "measured") or ""
                ch.samples.append(_sample(raw, _get(row, cm, "sample_ref"), mt.page, ch))
    return list(chars.values())


def _sample(raw: str, ref: str | None, page: int, ch: InspectionChar) -> Sample:
    value = parse_decimal(raw)
    if value is not None and ch.unit is None:
        m = re.search(r"[A-Za-zµμ\"]+$", raw)  # unit written after the value: '20.02 mm'
        if m and normalize_unit(m.group(0)):
            ch.unit, ch.unit_raw = normalize_unit(m.group(0)), m.group(0)
    return Sample(sample_ref=ref, value=value, raw=raw or None, source_page=page)


# --- PFMEA and Control Plan --------------------------------------------------------------------


def _special(row: list[str], cm: ColumnMap) -> SpecialChar:
    """Special-characteristic marker of a row. No special column at all = default (nothing recorded)."""
    return parse_special(_get(row, cm, "special")) if cm.col("special") is not None else SpecialChar()


def build_pfmea_rows(ex: Extracted, tables: list[MappedTable]) -> tuple[list[PfmeaRow], list[str]]:
    rows_out: list[PfmeaRow] = []
    warnings: list[str] = []
    for mt in tables:
        cm = mt.cmap
        last_step: tuple[str | None, str | None] = (None, None)
        for row in mt.rows:
            if not is_data_row(row, cm):
                continue
            fm = _get(row, cm, "failure_mode")
            if not fm:
                continue
            step, pstep = _get(row, cm, "step_no"), _get(row, cm, "process_step")
            inherited = False
            if not step and not pstep and last_step != (None, None):
                step, pstep, inherited = last_step[0], last_step[1], True  # merged-cell style FMEA
            last_step = (step, pstep)
            ref = _get(row, cm, "characteristic_ref")
            sev, occ, det = (parse_int(_get(row, cm, k)) for k in ("severity", "occurrence", "detection"))
            raw_sev = _get(row, cm, "severity")
            if raw_sev and sev is None:
                warnings.append(f"Row '{fm}': severity '{raw_sev}' is not a whole number; left empty")
            rows_out.append(
                PfmeaRow(
                    source_document=ex.filename, source_page=mt.page,
                    confidence=round(cm.confidence - (0.1 if inherited else 0.0), 2),
                    method="llm" if cm.method == "llm" else "table",
                    step_no=normalize_step_no(step), process_step=pstep, failure_mode=fm,
                    effect=_get(row, cm, "effect"), severity=sev, occurrence=occ, detection=det,
                    cause=_get(row, cm, "cause"), prevention_controls=_get(row, cm, "prevention_controls"),
                    detection_controls=_get(row, cm, "detection_controls"), characteristic_ref=ref,
                    characteristic_ref_norm=normalize_char_id(ref),
                    special=_special(row, cm),
                )
            )  # fmt: skip
    return rows_out, warnings


def build_control_plan_rows(ex: Extracted, tables: list[MappedTable]) -> list[ControlPlanRow]:
    out: list[ControlPlanRow] = []
    for mt in tables:
        cm = mt.cmap
        last_step: tuple[str | None, str | None] = (None, None)
        for row in mt.rows:
            if not is_data_row(row, cm):
                continue
            char = _get(row, cm, "characteristic")
            ref = _get(row, cm, "characteristic_ref")
            if not char and not ref:
                continue
            step, pstep = _get(row, cm, "step_no"), _get(row, cm, "process_step")
            inherited = False
            if not step and not pstep and last_step != (None, None):
                step, pstep, inherited = last_step[0], last_step[1], True
            last_step = (step, pstep)
            out.append(
                ControlPlanRow(
                    source_document=ex.filename, source_page=mt.page,
                    confidence=round(cm.confidence - (0.1 if inherited else 0.0), 2),
                    method="llm" if cm.method == "llm" else "table",
                    step_no=normalize_step_no(step), process_step=pstep, characteristic=char,
                    characteristic_ref=ref, characteristic_ref_norm=normalize_char_id(ref),
                    specification=_get(row, cm, "specification"), technique=_get(row, cm, "technique"),
                    sample_size=_get(row, cm, "sample_size"), frequency=_get(row, cm, "frequency"),
                    control_method=_get(row, cm, "control_method"),
                    reaction_plan=_get(row, cm, "reaction_plan"),
                    special=_special(row, cm),
                )
            )  # fmt: skip
    return out


# --- process flow and material report ----------------------------------------------------------

_STEP_LINE = re.compile(
    r"^\s*(?:op(?:eration)?\.?|step)?\s*(\d{1,3})(?![\d-])\s*[-–:.)→>]*\s+(\S.{2,})$", re.IGNORECASE
)


def build_process_steps(ex: Extracted, tables: list[MappedTable]) -> list[ProcessStep]:
    out: list[ProcessStep] = []
    for mt in tables:
        cm = mt.cmap
        for row in mt.rows:
            if not is_data_row(row, cm):
                continue
            desc = _get(row, cm, "description")
            if desc:
                out.append(
                    ProcessStep(
                        source_document=ex.filename, source_page=mt.page, confidence=cm.confidence,
                        step_no=normalize_step_no(_get(row, cm, "step_no")), description=desc,
                        step_type=_get(row, cm, "step_type"),
                    )
                )  # fmt: skip
    if out:
        return out
    for page in ex.pages:  # flow written as text lines ("OP 10  Receiving inspection")
        for line in page.text.splitlines():
            m = _STEP_LINE.match(line)
            if m:
                out.append(
                    ProcessStep(
                        source_document=ex.filename, source_page=page.page, confidence=0.75, method="regex",
                        step_no=normalize_step_no(m.group(1)), description=m.group(2).strip(),
                    )
                )  # fmt: skip
    return out


def build_material_properties(ex: Extracted) -> list[MaterialProperty]:
    out: list[MaterialProperty] = []
    for page in ex.pages:
        for table in page.tables:
            for row in table:
                if len(row) >= 2 and row[0].strip() and parse_decimal(row[1]) is not None:
                    out.append(
                        MaterialProperty(
                            source_document=ex.filename, source_page=page.page, confidence=0.9,
                            name=row[0].strip(), value=row[1].strip(),
                            unit=(row[2].strip() or None) if len(row) > 2 else None,
                        )
                    )  # fmt: skip
    return out


# --- orchestration -----------------------------------------------------------------------------

_KIND = {
    DocType.ENGINEERING_DRAWING: "drawing",
    DocType.DIMENSIONAL_INSPECTION_REPORT: "inspection",
    DocType.PFMEA: "pfmea",
    DocType.CONTROL_PLAN: "control_plan",
    DocType.PROCESS_FLOW_DIAGRAM: "process_flow",
}


def structure_document(ex: Extracted, classification: Classification, use_llm: bool) -> DocumentResult:
    """Build the DocumentResult for one readable, classified document."""
    doc_type = classification.doc_type or DocType.OTHER
    result = DocumentResult(
        filename=ex.filename, file_type=ex.file_type, classification=classification, n_pages=len(ex.pages)
    )
    if ex.json_spec is not None and classification.method == "json_spec":
        fields, chars = drawing_from_json_spec(ex)
        result.part_number, result.revision = fields["part_number"], fields["revision"]
        result.material, result.supplier = fields["material"], fields["supplier"]
        result.drawing_characteristics = chars
        return result

    fields = extract_header_fields(ex, doc_type, use_llm)
    result.part_number, result.revision = fields.get("part_number"), fields.get("revision")
    result.material, result.supplier = fields.get("material"), fields.get("supplier")
    for name in ("part_number", "revision"):
        if fields.get(name) is None:
            result.warnings.append(f"{name.replace('_', ' ').capitalize()} not found in document")

    kind = _KIND.get(doc_type)
    if kind is not None:
        tables = collect_tables(ex.pages, kind, use_llm)
        if not tables and doc_type != DocType.PROCESS_FLOW_DIAGRAM:
            result.warnings.append("No recognisable data table found - manual review recommended")
        if doc_type == DocType.ENGINEERING_DRAWING:
            result.drawing_characteristics = build_drawing_chars(ex, tables)
        elif doc_type == DocType.DIMENSIONAL_INSPECTION_REPORT:
            result.inspection_results = build_inspection_chars(ex, tables)
        elif doc_type == DocType.PFMEA:
            result.pfmea_rows, warns = build_pfmea_rows(ex, tables)
            result.warnings += warns
        elif doc_type == DocType.CONTROL_PLAN:
            result.control_plan_rows = build_control_plan_rows(ex, tables)
        elif doc_type == DocType.PROCESS_FLOW_DIAGRAM:
            result.process_steps = build_process_steps(ex, tables)
            if not result.process_steps:
                result.warnings.append("No process steps found - manual review recommended")
    elif doc_type == DocType.MATERIAL_TEST_REPORT:
        result.material_properties = build_material_properties(ex)
    return result
