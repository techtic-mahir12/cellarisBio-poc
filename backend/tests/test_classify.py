import pytest

from app import llm
from app.classify import classify, keyword_classify
from app.extract import Extracted, Page


def ex(title, body="", name="doc.pdf"):
    return Extracted(filename=name, file_type="pdf", pages=[Page(page=1, text=f"{title}\n{body}")])


@pytest.mark.parametrize(
    "title,body,expected",
    [
        ("Engineering Drawing", "Nominal Upper Tol Lower Tol", "engineering_drawing"),
        ("Process Flow Diagram", "Receiving inspection", "process_flow_diagram"),
        ("Process FMEA", "Failure Mode Severity Occurrence Detection", "pfmea"),
        ("Control Plan", "Reaction Plan Sample Size Control Method", "control_plan"),
        ("Dimensional Inspection Report", "Measured Actual Gauge", "dimensional_inspection_report"),
        ("Material Test Report", "Heat number chemical composition tensile yield", "material_test_report"),
    ],
)
def test_keyword_types(title, body, expected):
    c = keyword_classify(ex(title, body))
    assert c.doc_type.value == expected and c.method == "keyword" and 0.5 <= c.confidence <= 0.95


def test_checklist_mentioning_other_documents_is_other():
    body = (
        "Part Number: ABC-100\nRevision: B\nSupplier: Summit Tooling\nReason for submission: Initial submission\n"
        "Dimensional results | Attached\nMaterial test results | Attached\nControl plan | Attached\n"
        "Process flow diagram | Attached"
    )
    assert keyword_classify(ex("Part Submission Warrant (PSW)", body)).doc_type.value == "other"


def test_unrecognised_readable_document_is_other_with_reason():
    c = keyword_classify(ex("Lunch menu", "soup salad"))
    assert c.doc_type.value == "other" and "No type scored clearly" in c.reason


def test_llm_answer_is_used_when_confident(monkeypatch):
    monkeypatch.setattr(llm, "extract_json", lambda *a, **k: {"doc_type": "pfmea", "confidence": 0.93, "reason": "FMEA"})
    c = classify(ex("Untitled", "failure mode"), use_llm=True)
    assert (c.doc_type.value, c.method, c.confidence) == ("pfmea", "llm", 0.93)


def test_llm_failure_or_nonsense_falls_back_to_keywords(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no network")

    monkeypatch.setattr(llm, "extract_json", boom)
    c = classify(ex("Control Plan", "Reaction Plan Sample Size"), use_llm=True)
    assert c.doc_type.value == "control_plan" and c.method == "keyword_fallback" and "LLM failed" in c.reason

    monkeypatch.setattr(llm, "extract_json", lambda *a, **k: {"doc_type": "invoice", "confidence": 0.99})
    assert classify(ex("Control Plan", "Reaction Plan Sample Size"), use_llm=True).method == "keyword_fallback"

    monkeypatch.setattr(llm, "extract_json", lambda *a, **k: {"doc_type": "pfmea", "confidence": 0.2})
    c = classify(ex("Control Plan", "Reaction Plan Sample Size"), use_llm=True)
    assert c.doc_type.value == "control_plan" and "LLM unsure" in c.reason


def test_rules_only_mode_never_calls_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM must not be called")

    monkeypatch.setattr(llm, "extract_json", boom)
    assert classify(ex("Process FMEA", "Failure Mode Severity"), use_llm=False).doc_type.value == "pfmea"
