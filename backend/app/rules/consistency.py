"""Cross-document consistency: part number, revision, material, special-characteristic flags, PFD vs PFMEA."""

from app import matching
from app.config import load_yaml
from app.normalize import normalize_step_no
from app.rules import docs_of, ev, not_comparable, priority_for
from app.schemas import DocType, DocumentResult, Finding, HeaderField

FIELDS = {
    "part_number": ("part_number_mismatch", "Part number"),
    "revision": ("revision_mismatch", "Revision"),
    "material": ("material_mismatch", "Material"),
}


def _norm(h: HeaderField | None) -> str | None:
    return (h.normalized or h.value) if h and h.value else None


def _reference(results: list[DocumentResult], field: str) -> DocumentResult | None:
    """The drawing is the reference; with no drawing value, the most common value is."""
    for d in docs_of(results, DocType.ENGINEERING_DRAWING):
        if _norm(getattr(d, field)):
            return d
    vals = [(r, _norm(getattr(r, field))) for r in results if r.status == "ok" and _norm(getattr(r, field))]
    if not vals:
        return None
    from collections import Counter

    top = Counter(v for _, v in vals).most_common(1)[0][0]
    return next(r for r, v in vals if v == top)


def header_findings(results: list[DocumentResult], user_part_number: str | None = None) -> list[Finding]:
    out: list[Finding] = []
    for field, (ftype, label) in FIELDS.items():
        ref = _reference(results, field)
        if ref is None:
            continue
        ref_h = getattr(ref, field)
        for r in results:
            h = getattr(r, field)
            if r is ref or r.status != "ok" or not _norm(h) or _norm(h) == _norm(ref_h):
                continue
            out.append(Finding(
                rule_id=f"consistency.{field}", type=ftype, category="consistency",
                title=f"{label} mismatch: {r.filename} shows {h.value}, {ref.filename} shows {ref_h.value}",
                priority=priority_for(ftype),
                facts={"field": label, "document": r.filename, "found": h.value or "",
                       "reference_document": ref.filename, "expected": ref_h.value or ""},
                evidence=[ev(ref.filename, ref_h.source_page, f"Reference {label.lower()}", value=ref_h.value),
                          ev(r.filename, h.source_page, f"{label} differs", value=h.value)],
            ))  # fmt: skip
    if user_part_number:
        from app.normalize import normalize_part_number

        ref = _reference(results, "part_number")
        if ref and normalize_part_number(user_part_number) != _norm(ref.part_number):
            h = ref.part_number
            out.append(Finding(
                rule_id="consistency.user_part_number", type="part_number_mismatch", category="consistency",
                title=f"Part number entered ({user_part_number}) differs from {ref.filename} ({h.value})",
                priority=priority_for("part_number_mismatch"),
                facts={"field": "Part number", "document": "Upload form", "found": user_part_number,
                       "reference_document": ref.filename, "expected": h.value or ""},
                evidence=[ev("Upload form", None, "Part number entered by the user", value=user_part_number),
                          ev(ref.filename, h.source_page, "Part number in document", value=h.value)],
            ))  # fmt: skip
    return out


# --- special characteristics ---------------------------------------------------------------------


def _has_markers(rows) -> bool:
    return any(r.special.is_special for r in rows)


def link_rows(rows, name_of, drawing_chars) -> dict[int, int]:
    """Map row index -> drawing char index: by characteristic id when both have one, else by name."""
    def score(i, j):
        r, c = rows[i], drawing_chars[j]
        ref = getattr(r, "characteristic_ref_norm", None)
        if ref and c.characteristic_id_norm and ref == c.characteristic_id_norm:
            return 1.0
        return matching.text_score(name_of(r), c.name)

    return {m.left: m.right for m in matching.assign(len(rows), len(drawing_chars), score)}


def special_findings(results: list[DocumentResult]) -> list[Finding]:
    """Compare special flags only where the document actually has a marker column (see blockers)."""
    draws = docs_of(results, DocType.ENGINEERING_DRAWING)
    if not draws:
        return []
    drawing = draws[0]
    chars = drawing.drawing_characteristics
    if not _has_markers(chars):
        return []
    bad: dict[int, list[tuple[DocumentResult, object]]] = {}
    for dtype, attr, namer in ((DocType.PFMEA, "pfmea_rows", lambda r: r.failure_mode),
                               (DocType.CONTROL_PLAN, "control_plan_rows", lambda r: r.characteristic)):  # fmt: skip
        for d in docs_of(results, dtype):
            rows = getattr(d, attr)
            if not _has_markers(rows):
                continue
            for i, j in link_rows(rows, namer, chars).items():
                if rows[i].special.is_special != chars[j].special.is_special:
                    bad.setdefault(j, []).append((d, rows[i]))
    out: list[Finding] = []
    for j, items in sorted(bad.items()):
        c = chars[j]
        draw_cls = c.special.cls or ("special" if c.special.is_special else "not special")
        docs = ", ".join(sorted({d.filename for d, _ in items}))
        cid = c.characteristic_id_norm or c.characteristic_id or ""
        evid = [ev(drawing.filename, c.source_page, "Drawing flag", characteristic=c.name, flag=draw_cls)]
        for d, row in items:
            there = (row.special.raw or "not marked") if not row.special.is_special else row.special.raw
            evid.append(ev(d.filename, row.source_page, "Flag differs from drawing",
                           characteristic=getattr(row, "failure_mode", None) or getattr(row, "characteristic", None),
                           flag=there))  # fmt: skip
        out.append(Finding(
            rule_id="consistency.special_characteristic", type="special_char_inconsistent",
            category="consistency",
            title=f"Special characteristic flag inconsistent for {cid} {c.name or ''}".strip(),
            priority=priority_for("special_char_inconsistent"),
            facts={"characteristic_id": cid, "name": c.name or "", "drawing_flag": draw_cls, "documents": docs},
            evidence=evid,
        ))  # fmt: skip
    return out


# --- PFD vs PFMEA ----------------------------------------------------------------------------------


def pfd_pfmea_findings(results: list[DocumentResult], use_llm: bool = False) -> list[Finding]:
    pfds = docs_of(results, DocType.PROCESS_FLOW_DIAGRAM)
    pfmeas = docs_of(results, DocType.PFMEA)
    if not pfds or not pfmeas:
        return []
    pfd, pfmea = pfds[0], pfmeas[0]
    steps0 = [s for s in pfd.process_steps if s.description or s.step_no]
    if not steps0:
        return [not_comparable("consistency", pfd.filename, pfmea.filename, "no process steps were extracted from the flow diagram")]
    if not any(r.step_no or r.process_step for r in pfmea.pfmea_rows):
        return [not_comparable("consistency", pfd.filename, pfmea.filename, "no process step column was read from the PFMEA")]
    p_steps = {normalize_step_no(r.step_no) for r in pfmea.pfmea_rows if r.step_no}
    p_names = list({r.process_step for r in pfmea.pfmea_rows if r.process_step})
    steps = [s for s in pfd.process_steps if s.description or s.step_no]
    th = matching.cfg()["fuzzy_threshold"]
    unmatched = []
    for s in steps:
        if s.step_no and normalize_step_no(s.step_no) in p_steps:
            continue
        if any(matching.text_score(s.description, n) >= th for n in p_names):
            continue
        unmatched.append(s)
    cfg = load_yaml("rules")
    if len(steps) >= 2 and len(unmatched) / len(steps) >= cfg["comparison_failure_share"] and not use_llm:
        return [not_comparable("consistency", pfd.filename, pfmea.filename,
                               f"{len(unmatched)} of {len(steps)} process steps found no partner, so step names or numbers could not be read reliably")]  # fmt: skip
    if unmatched and use_llm and p_names:
        found = matching.llm_match([s.description or "" for s in unmatched], p_names, "process steps", use_llm)
        gone = {m.left for m in found}
        unmatched = [s for i, s in enumerate(unmatched) if i not in gone]
    out = []
    for s in unmatched:
        out.append(Finding(
            rule_id="consistency.pfd_pfmea", type="pfd_pfmea_gap", category="consistency",
            title=f"Process step {s.step_no or ''} {s.description or ''} is in the PFD but has no PFMEA rows".replace("  ", " "),
            priority=priority_for("pfd_pfmea_gap"),
            facts={"step_no": normalize_step_no(s.step_no) or s.step_no or "", "description": s.description or "",
                   "pfd": pfd.filename, "pfmea": pfmea.filename},
            evidence=[ev(pfd.filename, s.source_page, "Step in process flow", step=s.step_no, description=s.description),
                      ev(pfmea.filename, None, "No PFMEA row for this step")],
        ))  # fmt: skip
    return out
