"""PFMEA vs Control Plan: uncovered failure modes, weak controls, control-plan lines with no PFMEA row."""

from app import matching
from app.config import load_yaml
from app.normalize import normalize_step_no
from app.rules import docs_of, ev, not_comparable, priority_for, severity_priority
from app.schemas import ControlPlanRow, DocType, DocumentResult, Finding, PfmeaRow


def _same_step(p: PfmeaRow, c: ControlPlanRow) -> bool:
    if p.step_no and c.step_no:
        return normalize_step_no(p.step_no) == normalize_step_no(c.step_no)
    if p.process_step and c.process_step:
        return matching.text_score(p.process_step, c.process_step) >= matching.cfg()["fuzzy_threshold"]
    return False


def score(p: PfmeaRow, c: ControlPlanRow) -> float:
    cfg = matching.cfg()
    if p.characteristic_ref_norm and p.characteristic_ref_norm == c.characteristic_ref_norm:
        return 1.0
    same = _same_step(p, c)
    s = matching.text_score(p.failure_mode, c.characteristic)
    if same and s > 0.3:
        s = min(1.0, s + cfg["step_bonus"])
    if same and p.detection_controls and c.technique and matching.text_score(p.detection_controls, c.technique) >= 0.8:
        s = max(s, cfg["technique_match_score"])
    return s


def _populated(rows: list[ControlPlanRow], field: str) -> bool:
    return any(getattr(r, field) for r in rows)


def run(results: list[DocumentResult], use_llm: bool = False, pfd_gap_steps: list[dict] | None = None) -> list[Finding]:
    pfmeas, cps = docs_of(results, DocType.PFMEA), docs_of(results, DocType.CONTROL_PLAN)
    if not pfmeas or not cps:
        return []
    pfmea, cp = pfmeas[0], cps[0]
    prow = [r for r in pfmea.pfmea_rows if r.failure_mode]
    crow = cp.control_plan_rows
    th = matching.cfg()["fuzzy_threshold"]
    if not prow or not crow:
        what = "failure modes" if not prow else "control lines"
        return [not_comparable("fmea_cp", pfmea.filename, cp.filename, f"no {what} were extracted")]
    # many PFMEA rows may share one control line, so each row picks its best control-plan line
    link: dict[int, tuple[int, float, str, str]] = {}
    for i, p in enumerate(prow):
        best = max(((score(p, c), j) for j, c in enumerate(crow)), default=(0.0, -1))
        if best[0] >= th:
            link[i] = (best[1], best[0], "exact" if best[0] >= 0.999 else "fuzzy", "")
    left = [i for i in range(len(prow)) if i not in link]
    covered = {v[0] for v in link.values()}
    right = [j for j in range(len(crow)) if j not in covered]
    sem = matching.llm_match([prow[i].failure_mode or "" for i in left],
                             [crow[j].characteristic or "" for j in right], "failure modes and controls", use_llm)  # fmt: skip
    for m in sem:
        link[left[m.left]] = (right[m.right], m.score, "llm", m.rationale)
    covered = {v[0] for v in link.values()}
    cfg = load_yaml("rules")
    if len(prow) >= cfg["comparison_min_items"] and 1 - len(link) / len(prow) >= cfg["comparison_failure_share"]:
        return [not_comparable("fmea_cp", pfmea.filename, cp.filename,
                               f"{len(prow) - len(link)} of {len(prow)} failure modes found no matching control, so the two tables could not be aligned reliably")]  # fmt: skip

    findings: list[Finding] = []
    for i, p in enumerate(prow):
        if i in link:
            continue
        pr = severity_priority(p.severity)
        findings.append(Finding(
            rule_id="fmea_cp.uncontrolled_failure_mode", type="fmea_cp_gap", category="fmea_cp",
            title=f"PFMEA failure mode '{p.failure_mode}' (severity {p.severity if p.severity is not None else 'not stated'}) has no Control Plan control",
            priority=pr,
            facts={"failure_mode": p.failure_mode or "", "step_no": p.step_no or "", "process_step": p.process_step or "",
                   "severity": str(p.severity) if p.severity is not None else "not stated"},
            evidence=[ev(pfmea.filename, p.source_page, "PFMEA row", step=p.step_no, failure_mode=p.failure_mode,
                         severity=p.severity, detection_controls=p.detection_controls),
                      ev(cp.filename, None, "No matching Control Plan line found")],
        ))  # fmt: skip

    required = [f for f in load_yaml("rules")["weak_control_fields"] if _populated(crow, f)]
    for i, (j, sc, method, why) in sorted(link.items()):
        c = crow[j]
        missing = [f for f in required if not getattr(c, f)]
        if not missing:
            continue
        findings.append(Finding(
            rule_id="fmea_cp.weak_control", type="weak_control", category="fmea_cp",
            title=f"Weak control for '{c.characteristic}': missing {', '.join(m.replace('_', ' ') for m in missing)}",
            priority=priority_for("weak_control"),
            facts={"characteristic": c.characteristic or "", "failure_mode": prow[i].failure_mode or "",
                   "missing": ", ".join(missing), "match_method": method, "match_score": f"{sc:.2f}"},
            evidence=[ev(cp.filename, c.source_page, "Control Plan line", characteristic=c.characteristic,
                         technique=c.technique or "(blank)", frequency=c.frequency or "(blank)",
                         reaction_plan=c.reaction_plan or "(blank)"),
                      ev(pfmea.filename, prow[i].source_page, "Matched PFMEA failure mode",
                         failure_mode=prow[i].failure_mode, severity=prow[i].severity, rationale=why)],
        ))  # fmt: skip
    # de-duplicate weak-control findings when several failure modes share one control line
    seen: set[str] = set()
    uniq = []
    for f in findings:
        key = f.facts.get("characteristic", "") + "|" + f.facts.get("missing", "") if f.type == "weak_control" else f.title
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    findings = uniq

    gap_steps = pfd_gap_steps or []
    for j, c in enumerate(crow):
        if j in covered or not (c.characteristic or c.process_step):
            continue
        if _in_gap_step(c, gap_steps):
            continue  # reported once at step level (pfd_pfmea_gap)
        findings.append(Finding(
            rule_id="fmea_cp.control_without_pfmea", type="cp_without_pfmea", category="fmea_cp",
            title=f"Control Plan line '{c.characteristic}' has no PFMEA failure mode",
            priority=priority_for("cp_without_pfmea"),
            facts={"characteristic": c.characteristic or "", "process_step": c.process_step or "",
                   "step_no": c.step_no or ""},
            evidence=[ev(cp.filename, c.source_page, "Control Plan line", characteristic=c.characteristic,
                         step=c.process_step),
                      ev(pfmea.filename, None, "No matching PFMEA row found")],
        ))  # fmt: skip
    return findings


def _in_gap_step(c: ControlPlanRow, gap_steps: list[dict]) -> bool:
    th = matching.cfg()["fuzzy_threshold"]
    for g in gap_steps:
        if c.step_no and g.get("step_no") and normalize_step_no(c.step_no) == g["step_no"]:
            return True
        if c.process_step and g.get("description") and matching.text_score(c.process_step, g["description"]) >= th:
            return True
    return False
