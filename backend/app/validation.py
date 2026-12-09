"""Modules 2-4 orchestrator: completeness, consistency, dimensional, PFMEA vs Control Plan, then explain.

DB-free: the review runner stores the result and eval/run_eval.py calls it directly.
"""

from app import explain
from app.config import load_yaml
from app.rules import completeness, consistency, dimensional, fmea_cp
from app.schemas import DocumentResult, Finding, ValidationResult

_PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def validate(
    results: list[DocumentResult], user_part_number: str | None = None, use_llm: bool = False,
    with_explanations: bool = True,
) -> ValidationResult:  # fmt: skip
    findings: list[Finding] = []
    findings += completeness.run(results)
    findings += consistency.header_findings(results, user_part_number)
    findings += consistency.special_findings(results)
    pfd_gaps = consistency.pfd_pfmea_findings(results, use_llm)
    findings += pfd_gaps
    dim, not_checked = dimensional.run(results, use_llm)
    findings += dim
    gap_steps = [{"step_no": f.facts.get("step_no"), "description": f.facts.get("description")} for f in pfd_gaps]
    findings += fmea_cp.run(results, use_llm, gap_steps)
    findings.sort(key=lambda f: (_PRIORITY_ORDER.get(f.priority, 3), f.category, f.title))
    if with_explanations:
        explain.explain_findings(findings, use_llm)
    return ValidationResult(findings=findings, not_checked=not_checked)


def run_validation(results: list[DocumentResult]) -> list[dict]:
    """Entry point used by eval/run_eval.py (rules + templates; no LLM calls from the eval path)."""
    return [f.model_dump(mode="json") for f in validate(results, use_llm=False, with_explanations=False).findings]


def overall_status(findings: list[Finding], needs_manual_review: list[str]) -> str:
    """Never 'approved' or 'rejected': this tool only recommends whether engineers must look."""
    return "Engineering review required" if findings or needs_manual_review else "No issues detected"


def summary_counts(findings: list[Finding]) -> dict:
    cats = {c: sum(1 for f in findings if f.category == c) for c in ("completeness", "consistency", "dimensional", "fmea_cp")}
    pri = {p: sum(1 for f in findings if f.priority == p) for p in ("High", "Medium", "Low")}
    return {"by_category": cats, "by_priority": pri, "total": len(findings),
            "required_documents": load_yaml("rules")["required_documents"]}  # fmt: skip
