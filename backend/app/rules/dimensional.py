"""Drawing vs dimensional inspection. Every sample is checked. All maths is Decimal (never the LLM).

Limits come from the drawing as signed offsets or explicit limits. Samples and limits are compared in
millimetres (exact Decimal factors from normalize.TO_MM); deviations are reported in the drawing unit.
Basic / reference / GD&T items are reported as NOT CHECKED with a reason, never as a pass.
"""

from dataclasses import dataclass
from decimal import Decimal

from app import matching
from app.config import load_yaml
from app.normalize import TO_MM
from app.rules import docs_of, ev, fmt, not_comparable, priority_for
from app.schemas import DocType, DocumentResult, DrawingChar, Finding, InspectionChar, NotChecked


@dataclass
class SampleCheck:
    ref: str
    raw: str
    deviation: Decimal | None  # in drawing unit; None when inside limits
    side: str | None  # "above upper limit" | "below lower limit" | None


def limits_of(c: DrawingChar) -> tuple[Decimal | None, Decimal | None]:
    """(lower, upper) in the drawing's own unit. Either may be None for one-sided dimensions."""
    if c.kind == "bilateral" and c.nominal is not None and c.upper_tol is not None and c.lower_tol is not None:
        return c.nominal + c.lower_tol, c.nominal + c.upper_tol
    if c.kind in ("limits", "min", "max"):
        return c.lower_limit, c.upper_limit
    return None, None


def check_sample(value: Decimal, lower: Decimal | None, upper: Decimal | None) -> tuple[Decimal | None, str | None]:
    """Return (deviation, side) for one sample already expressed in the limits' unit."""
    if upper is not None and value > upper:
        return value - upper, "above upper limit"
    if lower is not None and value < lower:
        return lower - value, "below lower limit"
    return None, None


def evaluate(c: DrawingChar, insp: InspectionChar) -> tuple[Decimal | None, Decimal | None, list[SampleCheck], str | None]:
    """Check every sample. Returns (lower, upper, checks, problem). problem = reason it cannot be done."""
    lower, upper = limits_of(c)
    if lower is None and upper is None:
        return None, None, [], "drawing limits incomplete"
    fd, fi = TO_MM.get(c.unit or ""), TO_MM.get(insp.unit or "")
    if fd is None:
        return lower, upper, [], "drawing unit not recognised"
    if fi is None:
        return lower, upper, [], "inspection unit missing or not recognised"
    lo_mm = lower * fd if lower is not None else None
    hi_mm = upper * fd if upper is not None else None
    checks: list[SampleCheck] = []
    for i, s in enumerate(insp.samples, start=1):
        if s.value is None:
            continue
        dev_mm, side = check_sample(s.value * fi, lo_mm, hi_mm)
        dev = None if dev_mm is None else dev_mm / fd
        checks.append(SampleCheck(s.sample_ref or f"sample {i}", s.raw or fmt(s.value), dev, side))
    return lower, upper, checks, None


def _match(draws: list[DrawingChar], insps: list[InspectionChar]) -> dict[int, int]:
    def score(i: int, j: int) -> float:
        d, r = draws[i], insps[j]
        if d.characteristic_id_norm and d.characteristic_id_norm == r.characteristic_id_norm:
            return 1.0
        return matching.text_score(d.name, r.name)

    return {m.left: m.right for m in matching.assign(len(draws), len(insps), score)}


def run(results: list[DocumentResult], use_llm: bool = False) -> tuple[list[Finding], list[NotChecked]]:
    findings: list[Finding] = []
    not_checked: list[NotChecked] = []
    drawings = docs_of(results, DocType.ENGINEERING_DRAWING)
    reports = docs_of(results, DocType.DIMENSIONAL_INSPECTION_REPORT)
    if not drawings or not reports:
        return findings, not_checked
    drawing, report = drawings[0], reports[0]
    draws, insps = drawing.drawing_characteristics, report.inspection_results
    if not draws:
        return [not_comparable("dimensional", drawing.filename, report.filename, "no characteristics were extracted from the drawing")], not_checked
    if not insps:
        return [not_comparable("dimensional", drawing.filename, report.filename, "no inspection results were extracted from the report")], not_checked
    pairs = _match(draws, insps)
    cfg = load_yaml("rules")
    if len(draws) >= cfg["comparison_min_items"] and 1 - len(pairs) / len(draws) >= cfg["comparison_failure_share"] and not use_llm:
        return [not_comparable("dimensional", drawing.filename, report.filename,
                               f"{len(draws) - len(pairs)} of {len(draws)} drawing characteristics found no inspection line, so characteristic names or numbers could not be aligned reliably")], not_checked  # fmt: skip
    left = [i for i in range(len(draws)) if i not in pairs]
    right = [j for j in range(len(insps)) if j not in pairs.values()]
    for m in matching.llm_match([draws[i].name or "" for i in left], [insps[j].name or "" for j in right],
                                "drawing characteristics and inspection report lines", use_llm):  # fmt: skip
        pairs[left[m.left]] = right[m.right]

    judged: list[int] = []  # characteristics with at least one sample out of tolerance
    n_checked = 0
    for i, c in enumerate(draws):
        cid = c.characteristic_id_norm or c.characteristic_id or ""
        label = f"{cid} {c.name or ''}".strip()
        insp = insps[pairs[i]] if i in pairs else None
        if c.kind == "not_checkable":
            reason = c.not_checkable_reason or "not a plain tolerance"
            not_checked.append(NotChecked(characteristic_id=cid or None, name=c.name, document=drawing.filename,
                                          page=c.source_page, reason=reason + ("" if insp else "; not in inspection report")))  # fmt: skip
            if insp is None and not any(w in reason.lower() for w in ("reference", "basic")):
                findings.append(_missing(drawing, report, c, cid, label))
            continue
        if insp is None:
            findings.append(_missing(drawing, report, c, cid, label))
            continue
        lower, upper, checks, problem = evaluate(c, insp)
        n_checked += 0 if problem else 1
        if problem:
            not_checked.append(NotChecked(characteristic_id=cid or None, name=c.name, document=report.filename,
                                          page=insp.source_page, reason=problem))  # fmt: skip
            continue
        bad = [x for x in checks if x.side]
        if bad:
            judged.append(i)
        spec = f"{fmt(lower) or 'no lower limit'} to {fmt(upper) or 'no upper limit'} {c.unit or ''}".strip()
        if bad:
            fails = [f"{x.ref}: measured {x.raw}, {fmt(x.deviation)} {c.unit} {x.side}" for x in bad]
            facts = {"characteristic_id": cid, "name": c.name or "", "drawing_limits": spec, "unit": c.unit or "",
                     "samples_checked": str(len(checks)), "samples_failing": str(len(bad)),
                     "failing_samples": "; ".join(fails)}  # fmt: skip
            first = bad[0]
            findings.append(Finding(
                rule_id="dimensional.tolerance", type="out_of_tolerance", category="dimensional",
                title=f"{label}: {len(bad)} of {len(checks)} samples out of tolerance "
                      f"({first.ref} {fmt(first.deviation)} {c.unit} {first.side})",
                priority=priority_for("out_of_tolerance"), facts=facts,
                evidence=[ev(drawing.filename, c.source_page, "Drawing requirement", characteristic=label,
                             limits=spec, raw_spec=c.raw_spec),
                          ev(report.filename, insp.source_page, "Failing samples", characteristic=label,
                             **{x.ref: f"{x.raw} ({fmt(x.deviation)} {x.side})" for x in bad})],
            ))  # fmt: skip
        blanks = [s for s in insp.samples if s.value is None]
        if blanks:
            refs = ", ".join(s.sample_ref or "?" for s in blanks)
            raws = "; ".join(f"{s.sample_ref or '?'}='{s.raw or ''}'" for s in blanks)
            findings.append(Finding(
                rule_id="dimensional.unreadable_result", type="unreadable_measurement", category="dimensional",
                title=f"{label}: blank or non-numeric result ({refs})",
                priority=priority_for("unreadable_measurement"),
                facts={"characteristic_id": cid, "name": c.name or "", "samples": refs, "values_found": raws},
                evidence=[ev(report.filename, insp.source_page, "Result not a number; not guessed",
                             characteristic=label, samples=raws)],
            ))  # fmt: skip
    # Plausibility: when most checked characteristics fail at once, the likely cause is a misread column
    # or unit, not the parts. Report one "comparison not possible" instead of a list of defects.
    oot = [f for f in findings if f.type == "out_of_tolerance"]
    if n_checked >= cfg["comparison_min_items"] and len(judged) / n_checked >= cfg["comparison_failure_share"]:
        findings = [f for f in findings if f.type != "out_of_tolerance"]
        findings.append(not_comparable("dimensional", drawing.filename, report.filename,
                                       f"{len(oot)} of {n_checked} characteristics would be out of tolerance, which points to a "
                                       "misread value column or unit rather than the parts; values not judged"))  # fmt: skip
    return findings, not_checked


def _missing(drawing: DocumentResult, report: DocumentResult, c: DrawingChar, cid: str, label: str) -> Finding:
    special = c.special.is_special
    ftype = "missing_characteristic_special" if special else "missing_characteristic"
    return Finding(
        rule_id="dimensional.missing", type="missing_characteristic", category="dimensional",
        title=f"{label}: on the drawing but not in the inspection report" + (" (special characteristic)" if special else ""),
        priority=priority_for(ftype),
        facts={"characteristic_id": cid, "name": c.name or "", "special": "yes" if special else "no",
               "drawing": drawing.filename, "inspection_report": report.filename},
        evidence=[ev(drawing.filename, c.source_page, "Drawing characteristic", characteristic=label,
                     spec=c.raw_spec),
                  ev(report.filename, None, "No inspection result found for this characteristic")],
    )  # fmt: skip
