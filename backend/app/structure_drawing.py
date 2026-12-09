"""Engineering drawing rows -> DrawingChar.

Supports the tolerance styles a drawing table can use: nominal +/- tolerance (split columns or one
text cell), limit dimensions (19.95 / 20.05), one-sided max/min, and "not_checkable" for basic,
reference and GD&T callouts (with the reason). A tolerance is never invented: if a row has no stated
tolerance it is not_checkable, not "assumed general tolerance".
"""

from decimal import Decimal

from app.extract import Extracted
from app.normalize import (
    normalize_char_id,
    normalize_unit,
    parse_decimal,
    parse_spec,
    parse_special,
    split_name_marker,
)
from app.schemas import DrawingChar, HeaderField, SpecialChar
from app.tables import ColumnMap, MappedTable, cell, is_data_row, unit_for

_HEADER_NAMES = ("part_number", "revision", "material", "supplier")


def _dc(base: dict, **kw) -> DrawingChar:
    """DrawingChar with placeholder provenance; build_drawing_chars fills the real values in."""
    return DrawingChar(source_document="", **base, **kw)


def _from_spec_text(spec_text: str, base: dict) -> DrawingChar:
    sp = parse_spec(spec_text)
    unit_raw = base["unit_raw"] or sp.unit_raw
    base = {**base, "unit": normalize_unit(unit_raw), "unit_raw": unit_raw}
    return _dc(
        base,
        kind=sp.kind,
        nominal=sp.nominal,
        upper_tol=sp.upper_tol,
        lower_tol=sp.lower_tol,
        lower_limit=sp.lower_limit,
        upper_limit=sp.upper_limit,
        not_checkable_reason=sp.reason,
    )


def _drawing_from_cells(row: list[str], cm: ColumnMap, unit: str | None, unit_raw: str | None) -> DrawingChar:
    names = ("spec", "nominal", "upper_tol", "lower_tol", "tol", "lower_limit", "upper_limit", "note")
    c = {n: cell(row, cm, n) for n in names}
    numeric_cols = [c[n] for n in names if n not in ("spec", "note")]
    base = {"unit": unit, "unit_raw": unit_raw, "raw_spec": " | ".join(v for v in c.values() if v) or None}

    # 1) Requirement written as one text cell ("20.00 ±0.05", "19.95 / 20.05", "6.30 max", ...).
    if c["spec"] and not any(numeric_cols):
        return _from_spec_text(c["spec"], base)

    # 2) Basic / reference / GD&T written in the notes column.
    if c["note"]:
        sp = parse_spec(c["note"])
        explained = sp.reason and not sp.reason.startswith(("Unrecognised", "Nominal only"))
        if sp.kind == "not_checkable" and explained:
            nominal = parse_decimal(c["nominal"])
            return _dc(base, kind="not_checkable", nominal=nominal, not_checkable_reason=sp.reason)

    # 3) Numeric columns.
    nominal = parse_decimal(c["nominal"])
    ll, ul = parse_decimal(c["lower_limit"]), parse_decimal(c["upper_limit"])
    up, lo, sym = parse_decimal(c["upper_tol"]), parse_decimal(c["lower_tol"]), parse_decimal(c["tol"])
    if ll is not None or ul is not None:
        kind = "limits" if (ll is not None and ul is not None) else ("min" if ll is not None else "max")
        return _dc(base, kind=kind, nominal=nominal, lower_limit=ll, upper_limit=ul)
    if nominal is not None and (up is not None or lo is not None or sym is not None):
        if sym is not None:
            up, lo = abs(sym), -abs(sym)
        elif up is not None and lo is not None:
            lo = -abs(lo)  # a "lower tolerance" column holds a magnitude or a negative: both mean below
        else:
            reason = "Only one tolerance direction is stated; the other was left blank, not assumed"
            return _dc(
                base,
                kind="not_checkable",
                nominal=nominal,
                upper_tol=up,
                lower_tol=lo,
                not_checkable_reason=reason,
            )
        return _dc(base, kind="bilateral", nominal=nominal, upper_tol=up, lower_tol=lo)
    if nominal is not None:
        reason = "Nominal only - no tolerance stated on the drawing; none assumed"
    else:
        reason = "No numeric requirement found in this row"
    return _dc(base, kind="not_checkable", nominal=nominal, not_checkable_reason=reason)


def build_drawing_chars(ex: Extracted, tables: list[MappedTable]) -> list[DrawingChar]:
    out: list[DrawingChar] = []
    for mt in tables:
        cm = mt.cmap
        for row in mt.rows:
            if not is_data_row(row, cm):
                continue
            cid = cell(row, cm, "characteristic_id")
            name, name_marker = split_name_marker(cell(row, cm, "name"))
            if not cid and not name:
                continue
            special = parse_special(cell(row, cm, "special"))
            if name_marker and not special.is_special:
                special = name_marker
            unit, unit_raw = unit_for(cm, row)
            ch = _drawing_from_cells(row, cm, unit, unit_raw)
            ch.characteristic_id, ch.characteristic_id_norm = cid, normalize_char_id(cid)
            ch.name, ch.special = name, special
            ch.source_document, ch.source_page = ex.filename, mt.page
            ch.confidence = cm.confidence
            ch.method = "llm" if cm.method == "llm" else "table"
            out.append(ch)
    return out


def drawing_from_json_spec(ex: Extracted) -> tuple[dict[str, HeaderField | None], list[DrawingChar]]:
    """Manually verified specification JSON: the documented stand-in for a real drawing."""
    from app.structure import _NORMALIZERS  # local import: structure imports this module

    spec = ex.json_spec or {}
    prov = {"source_document": ex.filename, "source_page": None, "confidence": 1.0, "method": "json_spec"}
    fields: dict[str, HeaderField | None] = {}
    for name in _HEADER_NAMES:
        v = spec.get(name)
        fields[name] = HeaderField(**prov, value=str(v), normalized=_NORMALIZERS[name](str(v))) if v else None
    return fields, [_json_char(item, prov) for item in spec.get("characteristics", [])]


def _json_char(item: dict, prov: dict) -> DrawingChar:
    def dec(key: str) -> Decimal | None:
        return parse_decimal(str(item[key])) if item.get(key) is not None else None

    lower, upper = dec("lower_limit"), dec("upper_limit")
    kind = item.get("kind") or ("limits" if lower is not None and upper is not None else "bilateral")
    special = parse_special(str(item["special"])) if item.get("special") is not None else SpecialChar()
    return DrawingChar(
        **prov,
        characteristic_id=item.get("characteristic_id"),
        characteristic_id_norm=normalize_char_id(item.get("characteristic_id")),
        name=item.get("name"),
        kind=kind,
        nominal=dec("nominal"),
        upper_tol=dec("upper_tol"),
        lower_tol=dec("lower_tol"),
        lower_limit=lower,
        upper_limit=upper,
        unit=normalize_unit(item.get("unit")),
        unit_raw=item.get("unit"),
        special=special,
        not_checkable_reason=item.get("not_checkable_reason"),
    )
