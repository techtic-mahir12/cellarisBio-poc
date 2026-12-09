"""Deterministic normalisation: part numbers, revisions, units, characteristic IDs, drawing specs.

No LLM and no floats here. Anything that cannot be read with confidence returns None (or a
"not_checkable" result with a reason) instead of a guess.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.config import load_yaml
from app.schemas import SpecialChar

# --- numbers and units -------------------------------------------------------------------------

MINUS = "−"
UNIT_ALIASES = {
    "mm": "mm", "millimeter": "mm", "millimeters": "mm", "millimetre": "mm",
    "cm": "cm", "m": "m",
    "in": "in", "inch": "in", "inches": "in", '"': "in",
    "um": "um", "µm": "um", "μm": "um", "micron": "um", "microns": "um", "micrometer": "um",
}  # fmt: skip
TO_MM = {  # exact conversion factors to millimetres
    "mm": Decimal("1"), "cm": Decimal("10"), "m": Decimal("1000"),
    "in": Decimal("25.4"), "um": Decimal("0.001"),
}  # fmt: skip
_NUM = r"[-+]?\d+(?:[.,]\d+)?|[-+]?\.\d+"
_UNIT_RE = r'(?:mm|millimet(?:er|re)s?|cm|m|in(?:ch(?:es)?)?|"|µm|μm|um|microns?)'


def parse_decimal(text: str | None) -> Decimal | None:
    """Parse '20.05', '+0.05', '20,05', '20.02 mm' into Decimal. None if not a clean number."""
    if text is None:
        return None
    s = str(text).strip().replace(MINUS, "-").replace(" ", " ")
    m = re.fullmatch(rf"({_NUM})\s*(?:{_UNIT_RE})?", s, flags=re.IGNORECASE)
    if not m:
        return None
    num = m.group(1)
    if "," in num and "." not in num:
        num = num.replace(",", ".")
    try:
        return Decimal(num)
    except InvalidOperation:
        return None


def normalize_unit(raw: str | None) -> str | None:
    """'MM', 'Millimeters', 'µm', 'inch' -> 'mm', 'um', 'in'. Unknown units return None."""
    if not raw:
        return None
    return UNIT_ALIASES.get(raw.strip().lower().strip("()[]. "))


def to_mm(value: Decimal, unit: str | None) -> Decimal | None:
    """Convert a length to millimetres with exact Decimal factors. None for unknown units."""
    factor = TO_MM.get(unit or "")
    return None if factor is None else value * factor


# --- identifiers -------------------------------------------------------------------------------


def normalize_part_number(raw: str | None) -> str | None:
    """'abc 100', 'ABC-100', 'ABC_100' -> 'ABC100'. Separators and case do not matter."""
    if not raw:
        return None
    out = re.sub(r"[^A-Z0-9]", "", raw.upper())
    return out or None


def normalize_revision(raw: str | None) -> str | None:
    """'Rev. B', 'REV-B', 'B (2024-01-05)', 'Revision 02' -> 'B', 'B', 'B', '2'."""
    if not raw:
        return None
    s = raw.strip()
    s = re.sub(r"^(?:revision|rev)\.?\s*[-:#]?\s*", "", s, flags=re.IGNORECASE)
    m = re.match(r"[A-Za-z0-9]+", s)
    if not m:
        return None
    tok = m.group(0).upper()
    return tok.lstrip("0") or "0" if tok.isdigit() else tok


def normalize_material(raw: str | None) -> str | None:
    """'AISI 1045', 'AISI-1045' -> 'AISI1045'. Different grades stay different."""
    if not raw:
        return None
    out = re.sub(r"[^A-Z0-9]", "", raw.upper())
    return out or None


def normalize_char_id(raw: str | None) -> str | None:
    """'C-1', 'c01', '1', 'Balloon 3', '#07', '2.0' -> 'C01', 'C01', 'C01', 'C03', 'C07', 'C02'.

    A sub-balloon such as '2.1' stays distinct ('2.1')."""
    if not raw:
        return None
    s = str(raw).strip()
    m = re.fullmatch(r"(?:[A-Za-z]{1,10}[\s\-_.#]*|#)?0*(\d{1,4})(?:\.0+)?", s)
    if m:
        return f"C{int(m.group(1)):02d}"
    out = re.sub(r"[^A-Z0-9.]", "", s.upper())
    return out or None


def normalize_step_no(raw: str | None) -> str | None:
    """'OP 10', '010', '10.0' -> '10'."""
    if not raw:
        return None
    m = re.search(r"\d+", str(raw))
    return str(int(m.group(0))) if m else str(raw).strip()


def parse_int(text: str | None) -> int | None:
    """Parse ratings such as '8', '8.0'. Returns None for anything else."""
    d = parse_decimal(text)
    if d is None or d != d.to_integral_value():
        return None
    return int(d)


# --- special characteristics -------------------------------------------------------------------


def _special_cfg() -> dict:
    return load_yaml("special_characteristics")


def parse_special(cell: str | None) -> SpecialChar:
    """Map a marker cell ('◆', 'SC', 'CC', 'Critical', '-', '') to a SpecialChar."""
    cfg = _special_cfg()
    raw = (cell or "").strip()
    low = raw.lower()
    if low in cfg["not_special"]:
        return SpecialChar(is_special=False, raw=raw or None)
    if low in cfg["tokens"]:
        return SpecialChar(is_special=True, cls=cfg["tokens"][low], raw=raw)
    for ch in raw:
        if ch in cfg["symbols"]:
            return SpecialChar(is_special=True, cls=cfg["symbols"][ch], raw=raw)
    # Present but unknown: keep it, flag it, do not guess either way.
    return SpecialChar(is_special=False, cls=None, raw=raw, recognised=False)


def split_name_marker(name: str | None) -> tuple[str | None, SpecialChar | None]:
    """'◆ Bore diameter' -> ('Bore diameter', SpecialChar). No marker -> (name, None)."""
    if not name:
        return name, None
    cfg = _special_cfg()
    stripped = name.strip()
    symbols = cfg["symbols"]
    for pos, rest in ((0, stripped[1:]), (-1, stripped[:-1])):
        if stripped and stripped[pos] in symbols:
            marker = stripped[pos]
            return rest.strip(), SpecialChar(is_special=True, cls=symbols[marker], raw=marker)
    return stripped, None


# --- drawing specification text ----------------------------------------------------------------

GDT_WORDS = (
    "position|flatness|perpendicularity|concentricity|runout|run-out|profile|parallelism|"
    "cylindricity|straightness|circularity|angularity|symmetry|pos"
)
GDT_RE = re.compile(rf"(?:\b(?:{GDT_WORDS})\b|[⌖⏥⏊∥⌭⌓◎↗⌯⏤○])", re.IGNORECASE)
DATUM_RE = re.compile(r"[⌀Øø]?\s*\d+(?:[.,]\d+)?\s+(?:\|?\s*[A-Z]\s*\|?\s*){1,3}$")
PREFIX_RE = re.compile(r"^[⌀Øø∅]\s*|^R\s*(?=\d)|^R[az]\s*(?=[\d≤<≥>])", re.IGNORECASE)


@dataclass
class SpecParse:
    kind: str  # bilateral | limits | max | min | not_checkable
    nominal: Decimal | None = None
    upper_tol: Decimal | None = None
    lower_tol: Decimal | None = None
    lower_limit: Decimal | None = None
    upper_limit: Decimal | None = None
    unit_raw: str | None = None
    reason: str | None = None
    ok: bool = True
    notes: list[str] = field(default_factory=list)


def parse_spec(text: str | None) -> SpecParse:
    """Parse a drawing requirement written as one text cell.

    Handles: '20.00 ±0.05', '20.00 +0.05/-0.03', '19.95 / 20.05', '19.95 – 20.05', '6.30 max',
    'min 2.50', '≤ 1.6 µm', '(45.0)' reference, '50.00 BASIC', 'POS ⌀0.10 A B' (GD&T).
    Anything else is 'not_checkable' with a reason. No tolerance is ever invented.
    """
    raw = (text or "").strip()
    if not raw:
        return SpecParse(kind="not_checkable", reason="No specification text", ok=False)
    s = raw.replace(MINUS, "-").replace(" ", " ")
    unit_m = re.search(rf"(?<![A-Za-z])({_UNIT_RE})\s*$", s, flags=re.IGNORECASE)
    unit_raw = unit_m.group(1) if unit_m else None
    body = s[: unit_m.start()].strip() if unit_m else s

    if GDT_RE.search(body) or DATUM_RE.search(body):
        return SpecParse(
            kind="not_checkable",
            unit_raw=unit_raw,
            reason="GD&T callout - not evaluated automatically; needs engineering check",
        )
    if re.search(r"\bbasic\b|^\[.*\]$", body, flags=re.IGNORECASE):
        return SpecParse(
            kind="not_checkable", unit_raw=unit_raw,
            reason="Basic dimension - tolerance is defined by a GD&T frame, not stated here",
        )  # fmt: skip
    if re.fullmatch(r"\(.*\)", body) or re.search(r"\bref\.?\b", body, flags=re.IGNORECASE):
        return SpecParse(
            kind="not_checkable", unit_raw=unit_raw, reason="Reference dimension - no tolerance"
        )

    core = PREFIX_RE.sub("", body.strip())
    num = r"(\d+(?:[.,]\d+)?|\.\d+)"

    def D(x: str) -> Decimal:  # noqa: N802
        return Decimal(x.replace(",", "."))

    flags = re.IGNORECASE
    max_re = rf"(?:max(?:imum)?\.?|≤|<=)\s*{num}|{num}\s*(?:max(?:imum)?\.?)"
    min_re = rf"(?:min(?:imum)?\.?|≥|>=)\s*{num}|{num}\s*(?:min(?:imum)?\.?)"
    m = re.fullmatch(max_re, core, flags=flags)
    if m:
        return SpecParse(kind="max", upper_limit=D(m.group(1) or m.group(2)), unit_raw=unit_raw)
    m = re.fullmatch(min_re, core, flags=flags)
    if m:
        return SpecParse(kind="min", lower_limit=D(m.group(1) or m.group(2)), unit_raw=unit_raw)
    m = re.fullmatch(rf"{num}\s*(?:±|\+/-|\+-)\s*{num}", core)
    if m:
        t = D(m.group(2))
        return SpecParse(
            kind="bilateral", nominal=D(m.group(1)), upper_tol=t, lower_tol=-t, unit_raw=unit_raw
        )
    m = re.fullmatch(rf"{num}\s*\+\s*{num}\s*(?:/|\s)\s*-\s*{num}", core)
    if m:
        return SpecParse(
            kind="bilateral", nominal=D(m.group(1)), upper_tol=D(m.group(2)),
            lower_tol=-D(m.group(3)), unit_raw=unit_raw,
        )  # fmt: skip
    m = re.fullmatch(rf"{num}\s*-\s*{num}\s*(?:/|\s)\s*\+\s*{num}", core)
    if m:
        return SpecParse(
            kind="bilateral", nominal=D(m.group(1)), upper_tol=D(m.group(3)),
            lower_tol=-D(m.group(2)), unit_raw=unit_raw,
        )  # fmt: skip
    m = re.fullmatch(rf"{num}\s*(?:/|–|—|\bto\b)\s*{num}", core, flags=re.IGNORECASE)
    if m:
        a, b = D(m.group(1)), D(m.group(2))
        sp = SpecParse(kind="limits", lower_limit=min(a, b), upper_limit=max(a, b), unit_raw=unit_raw)
        if a > b:
            sp.notes.append("Limits were written high/low; read as lower/upper")
        return sp
    if re.fullmatch(num, core):
        return SpecParse(
            kind="not_checkable", nominal=D(core), unit_raw=unit_raw,
            reason="Nominal only - no tolerance stated on the drawing; none assumed",
        )  # fmt: skip
    return SpecParse(
        kind="not_checkable", unit_raw=unit_raw, reason=f"Unrecognised specification: {raw!r}", ok=False
    )
