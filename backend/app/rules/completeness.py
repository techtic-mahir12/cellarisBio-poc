"""Completeness: required document types (config/rules.yaml, pending JG confirmation)."""

from app.config import load_yaml
from app.rules import docs_of, ev, priority_for
from app.schemas import DocType, DocumentResult, Finding

LABELS = {
    "engineering_drawing": "Engineering drawing",
    "process_flow_diagram": "Process flow diagram",
    "pfmea": "PFMEA",
    "control_plan": "Control plan",
    "dimensional_inspection_report": "Dimensional inspection report",
    "material_test_report": "Material test report",
}


def run(results: list[DocumentResult]) -> list[Finding]:
    out: list[Finding] = []
    inventory = ", ".join(r.filename for r in results) or "none"
    unreadable = [r for r in results if r.status != "ok"]
    missing = [t for t in load_yaml("rules")["required_documents"] if not docs_of(results, DocType(t))]
    # An unreadable file could be one of the missing types. Do not also call it "missing": report it
    # once as "manual review required" and only report the types the unreadable files cannot explain.
    maybe = ", ".join(LABELS.get(t, t) for t in missing[: len(unreadable)])
    for t in missing[len(unreadable):]:
        label = LABELS.get(t, t)
        out.append(Finding(
            rule_id="completeness.required_document", type="missing_document", category="completeness",
            title=f"Required document missing: {label}", priority=priority_for("missing_document"),
            facts={"document_type": label, "documents_received": inventory},
            evidence=[ev("(package)", None, f"No uploaded document was classified as {label}",
                         documents_received=inventory)],
        ))  # fmt: skip
    for r in unreadable:
        reason = r.status_message or r.status
        out.append(Finding(
            rule_id="completeness.not_machine_readable", type="document_not_machine_readable",
            category="completeness", title=f"No text extracted: {r.filename} (manual review required)",
            priority=priority_for("document_not_machine_readable"),
            facts={"document": r.filename, "reason": reason, "may_be_missing_type": maybe},
            evidence=[ev(r.filename, None, reason)],
        ))  # fmt: skip
    return out
