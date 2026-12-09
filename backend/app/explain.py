"""Explanation + recommended action for every finding of a package, in ONE batched LLM call.

Safety net: after the call, every number in an explanation/action must appear in that finding's facts
(or title/evidence). Any extra or different number -> the template text is used for that finding.
Without an API key the templates are used.
"""

import json
import logging
import re

from app import llm
from app.config import load_yaml
from app.schemas import Finding

logger = logging.getLogger(__name__)
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", ".") for n in _NUM.findall(text or "")}


def allowed_numbers(f: Finding) -> set[str]:
    texts = [f.title, *f.facts.values()]
    for e in f.evidence:
        texts += [e.document, e.note, *e.values.keys(), *e.values.values()]
    out: set[str] = set()
    for t in texts:
        out |= numbers_in(t)
    return out


def numbers_ok(f: Finding, explanation: str, action: str) -> bool:
    """True when every number written by the LLM exists in the finding's own facts."""
    return numbers_in(f"{explanation} {action}") <= allowed_numbers(f)


def template(f: Finding) -> tuple[str, str]:
    """Deterministic text built only from the finding's facts."""
    k = f.facts
    t = f.type
    if t == "out_of_tolerance":
        return (f"{k['characteristic_id']} {k['name']} must be within {k['drawing_limits']}. "
                f"{k['samples_failing']} of {k['samples_checked']} samples are outside: {k['failing_samples']}.",
                "Ask the supplier to confirm the measurements, contain affected parts and provide corrective action.")  # fmt: skip
    if t in ("part_number_mismatch", "revision_mismatch", "material_mismatch"):
        return (f"{k['field']} in {k['document']} is {k['found']}, but {k['reference_document']} shows {k['expected']}.",
                f"Confirm which {k['field'].lower()} is correct and ask the supplier to reissue the inconsistent document.")  # fmt: skip
    if t == "missing_characteristic":
        extra = " It is a special characteristic." if k.get("special") == "yes" else ""
        return (f"{k['characteristic_id']} {k['name']} is on the drawing but there is no result for it in the inspection report.{extra}",
                "Request the missing inspection results from the supplier.")  # fmt: skip
    if t == "special_char_inconsistent":
        return (f"{k['characteristic_id']} {k['name']} is flagged {k['drawing_flag']} on the drawing, but {k['documents']} do not match.",
                "Align the special-characteristic flags across drawing, PFMEA and Control Plan.")  # fmt: skip
    if t == "pfd_pfmea_gap":
        return (f"Step {k['step_no']} {k['description']} appears in {k['pfd']} but {k['pfmea']} has no rows for it.",
                "Ask the supplier to add this step to the PFMEA, or explain why it is not needed.")  # fmt: skip
    if t == "fmea_cp_gap":
        return (f"The PFMEA failure mode '{k['failure_mode']}' (step {k['step_no'] or 'n/a'}, severity {k['severity']}) has no matching control in the Control Plan.",
                "Ask the supplier to add a control for this failure mode, or show where it is controlled.")  # fmt: skip
    if t == "weak_control":
        return (f"The Control Plan line for '{k['characteristic']}' is missing: {k['missing']}.",
                "Ask the supplier to complete the control (measurement technique, frequency, reaction plan).")  # fmt: skip
    if t == "cp_without_pfmea":
        return (f"The Control Plan line '{k['characteristic']}' has no matching PFMEA failure mode.",
                "Ask the supplier to add the related failure mode to the PFMEA, or remove the control.")  # fmt: skip
    if t == "unreadable_measurement":
        return (f"{k['characteristic_id']} {k['name']} has results that are blank or not numeric ({k['values_found']}). They were not checked.",
                "Request readable measurement values from the supplier.")  # fmt: skip
    if t == "comparison_not_possible":
        return (f"{k['left']} and {k['right']} could not be compared automatically: {k['reason']}.",
                "Compare these two documents manually, or request a cleaner copy.")  # fmt: skip
    if t == "missing_document":
        return (f"No {k['document_type']} was found among the uploaded documents ({k['documents_received']}).",
                "Request the missing document from the supplier.")  # fmt: skip
    if t == "document_not_machine_readable":
        return (f"No text could be extracted from {k['document']}, so it was not reviewed: {k['reason']}.",
                "Review this document manually, or request a text-based copy.")  # fmt: skip
    return (f.title, "Engineering review required.")


def explain_findings(findings: list[Finding], use_llm: bool) -> None:
    """Fill explanation/action on every finding (in place). One LLM call for the whole package."""
    for f in findings:
        f.explanation, f.action = template(f)
        f.explanation_source = "template"
    if not use_llm or not findings:
        return
    payload = [{"id": i, "type": f.type, "priority": f.priority, "title": f.title, "facts": f.facts}
               for i, f in enumerate(findings)]  # fmt: skip
    prompt = load_yaml("prompts")["explain"].format(findings=json.dumps(payload, indent=1))
    try:
        data = llm.extract_json(prompt, '{"items": [{"id": 0, "explanation": "...", "action": "..."}]}',
                                max_tokens=4096)  # fmt: skip
    except Exception:  # noqa: BLE001 - any failure -> templates already in place
        logger.exception("Explanation call failed; using templates")
        return
    items = data.get("items", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    for it in items:
        try:
            f = findings[int(it["id"])]
            exp, act = str(it["explanation"]).strip(), str(it["action"]).strip()
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not exp or not act or not numbers_ok(f, exp, act):
            logger.warning("Explanation for finding %s rejected (numbers differ); template kept", it.get("id"))
            continue
        f.explanation, f.action, f.explanation_source = exp, act, "llm"
