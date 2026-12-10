import pytest
from metrics import field_accuracy, per_type_breakdown, precision_recall_f1


def test_field_accuracy():
    pred = [{"a": 1, "b": 2}, {"a": 1, "b": 3}]
    truth = [{"a": 1, "b": 2}, {"a": 2, "b": 3}]
    assert field_accuracy(pred, truth, ["a", "b"]) == {"a": 0.5, "b": 1.0}


def test_field_accuracy_length_mismatch():
    with pytest.raises(ValueError):
        field_accuracy([{}], [], ["a"])


def test_precision_recall_f1():
    m = precision_recall_f1([True, True, False, False], [True, False, True, False])
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == 0.5


def test_precision_recall_no_positives():
    m = precision_recall_f1([False, False], [False, False])
    assert m["precision"] == 0.0 and m["f1"] == 0.0


def test_per_type_breakdown():
    out = per_type_breakdown([True, False, True], ["x", "x", None])
    assert out == {"x": {"recall": 0.5, "caught": 1, "total": 2}}


# ---- S1-S12 scoring functions (tiny synthetic inputs)
import metrics as mt


def test_duplicate_pairs_perfect_and_false_merge():
    truth = {"a": "g1", "b": "g1", "c": "g2", "d": "g2", "e": None}
    perfect = mt.duplicate_pairs(truth, {"a": 1, "b": 1, "c": 2, "d": 2, "e": 3})
    assert perfect["passed"] and perfect["value"]["precision"] == 1.0 == perfect["value"]["recall"]
    bad = mt.duplicate_pairs(truth, {"a": 1, "b": 1, "c": 1, "d": 2, "e": 1})
    # predicted contact 1 = {a,b,c,e}: 6 pairs, tp = 1 (a,b); truth pairs = 2
    assert bad["value"]["pred_pairs"] == 6 + 0 and bad["value"]["tp_pairs"] == 1
    assert bad["value"]["recall"] == 0.5 and not bad["passed"] and bad["false_merge_samples"]


def test_job_change_check():
    person = {"x1": "P1", "x2": "P1", "y": "P2"}
    group = {"x1": "ga", "x2": "gb", "y": None}
    cls = {"x1": "exact", "x2": "job_change", "y": "exact"}
    ok = mt.job_change_check(person, group, cls, {"x1": 1, "x2": 2, "y": 3}, {frozenset({1, 2})})
    assert ok["passed"] and ok["value"]["pending_review_rows"] == 1
    merged = mt.job_change_check(person, group, cls, {"x1": 1, "x2": 1, "y": 1}, set())
    assert not merged["passed"] and merged["value"]["contacts_mixing_different_people"] == 1
    nopending = mt.job_change_check(person, group, cls, {"x1": 1, "x2": 2, "y": 3}, set())
    assert not nopending["passed"]


def test_stage_accuracy_confusion_worst():
    truth = {"T1": "Leads", "T2": "Qualify", "T3": "Win", "T4": "Win"}
    pred = {
        "T1": "Leads",
        "T2": {"stage": "Leads", "confidence": 0.9},
        "T3": {"stage": "Win", "confidence": 0.5},
    }
    r = mt.stage_accuracy(pred, truth)
    assert r["value"] == 0.5 and not r["passed"]
    assert r["confusion"]["Qualify"] == {"Leads": 1} and r["confusion"]["Win"] == {"Win": 1, "<missing>": 1}
    assert r["per_stage"]["Win"]["accuracy"] == 0.5
    assert [e["thread_id"] for e in r["worst_calls"]] == ["T2", "T4"]


def test_ambiguity():
    r = mt.ambiguity_result({"a": True, "b": True, "c": False}, {"a": True, "b": False, "c": True, "d": True})
    assert r["tp"] == 1 and r["fp"] == 1 and r["fn"] == 2
    assert r["value"]["recall"] == 1 / 3 and not r["passed"]


def test_grounding_checker():
    bodies = {"m1": "Hello  Anna,\nWe can sign the CDA this week.", "m2": "Price is “ten dollars” only"}
    ok = mt.grounding_check(
        [{"source": "s", "message_ids": ["m1"], "quote": "sign the CDA this week"}], bodies
    )
    assert ok["passed"] and ok["value"] == 1.0
    items = [
        {"source": "a", "message_ids": ["m1"], "quote": "sign the NDA"},
        {"source": "b", "message_ids": ["zzz"], "quote": "x"},
        {"source": "c", "message_ids": ["m2"], "quote": '"ten dollars" only'},
    ]
    r = mt.grounding_check(items, bodies)
    assert r["n_failures"] == 2 and not r["passed"]
    assert not mt.grounding_check([], bodies)["passed"]


def test_draft_quotes():
    body = 'You wrote "we can sign the CDA this week" and “short” so I follow up.'
    assert mt.draft_quotes(body) == ["we can sign the CDA this week"]


def test_routing_accuracy():
    t = {
        "a@x": {"tier": "3", "deal_type": "OTI", "bucket": "k1", "sender": "elmar"},
        "b@x": {"tier": "1", "deal_type": "OTI", "bucket": "k2", "sender": "alexa"},
    }
    p = {
        "a@x": {"tier": 3, "deal_type": "OTI", "bucket": "k1", "sender": "elmar"},
        "b@x": {"tier": 1, "deal_type": "OTI", "bucket": "kX", "sender": "alexa"},
    }
    r = mt.routing_accuracy(p, t)
    assert r["value"] == 0.5 and r["per_field"]["bucket"] == 0.5 and r["per_field"]["tier"] == 1.0
    assert r["error_samples"][0]["wrong"] == ["bucket"]


def test_bot_detection():
    truth = {"e1": True, "e2": True, "e3": False, "e4": False}
    r = mt.bot_detection({"e1": True, "e3": True}, truth, {"e1": "B1", "e2": "B2"})
    assert (r["tp"], r["fp"], r["fn"]) == (1, 1, 1) and not r["passed"]
    assert r["by_rule"]["B2"]["caught"] == 0 and r["by_rule"]["B1"]["caught"] == 1


def test_workflow_compare():
    exp = {"W1": [{"email_norm": "a", "type": "enrol", "key": "k"}], "W2": []}
    act = {
        "W1": [
            {"email_norm": "a", "type": "enrol", "key": "k"},
            {"email_norm": "b", "type": "enrol", "key": "k"},
        ]
    }
    r = mt.workflow_compare(exp, act)
    assert r["per_workflow"]["W1"]["precision"] == 0.5 and not r["passed"]
    assert r["per_workflow"]["W1"]["unexpected_samples"] == [["b", "enrol", "k"]]
    assert mt.workflow_compare(exp, {"W1": act["W1"][:1]})["passed"]


def test_dashboard_compare_and_xlsx(tmp_path):
    ref = {"unique_contacts": 5, "webinar": {"registrants": 3}}
    assert mt.dashboard_compare({"unique_contacts": 5, "webinar": {"registrants": 3}, "extra": 1}, ref)[
        "passed"
    ]
    bad = mt.dashboard_compare({"unique_contacts": 6, "webinar": {}}, ref)
    assert not bad["passed"] and len(bad["diffs"]) == 2
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Webinar"
    ws.append(["registrants", 3])
    ws.append(["unique contacts", 5])
    p = tmp_path / "ref.xlsx"
    wb.save(p)
    rows = mt.read_xlsx_rows(p)
    assert mt.dashboard_vs_xlsx(ref, rows)["passed"]
    assert not mt.dashboard_vs_xlsx({"unique_contacts": 9}, rows)["passed"]


def test_chatbot_scores():
    truth = [
        {
            "question_id": "q1",
            "in_scope": True,
            "expected_passage_ids": ["p1"],
            "expected_keywords": ["a", "b"],
        },
        {"question_id": "q2", "in_scope": False, "expected_passage_ids": [], "expected_keywords": []},
    ]
    r = mt.chatbot_qa_score(
        {
            "q1": {"text": "has A only", "sources": ["p1"], "in_scope": True},
            "q2": {"text": "no", "sources": [], "in_scope": False},
        },
        truth,
    )
    assert r["value"]["correct"] == 1.0 and r["value"]["correct_all_keywords"] == 0.0 and r["passed"]
    r2 = mt.chatbot_qa_score(
        {
            "q1": {"text": "a b", "sources": ["p9"], "in_scope": True},
            "q2": {"text": "x", "sources": [], "in_scope": True},
        },
        truth,
    )
    assert r2["value"]["correct"] == 0.0 and r2["value"]["refusal"] == 0.0 and not r2["passed"]
    lead = {
        "name": "Ann Lee",
        "email": "a@x.org",
        "organisation": "Uni",
        "research_area": "organoids",
        "interest": "OTI",
    }
    ok = mt.lead_fields_score({"c1": {**lead, "interest": "OTI platform"}}, {"c1": {"lead": lead}})
    assert ok["value"] == 1.0 and ok["passed"]
    assert mt.lead_fields_score({"c1": {**lead, "email": "z@x.org"}}, {"c1": {"lead": lead}})["value"] == 0.8


def test_conference_score():
    truth = {"i1": {"name": "Ann", "affiliation": "Uni", "email": "a@x.org", "research_topic": "t"}}
    r = mt.conference_score(
        {"i1": {"name": "ann", "affiliation": "Uni.", "email": "a@x.org", "research_topic": "t"}},
        truth,
        {"i1": "a@x.org"},
        {"i1": {"a@x.org"}},
    )
    assert r["passed"] and r["value"]["field_accuracy"] == 1.0


def test_speed_cost():
    rows = [{"purpose": "stage_infer", "cost_usd": 0.2}, {"purpose": "draft", "cost_usd": 0.1}]
    r = mt.speed_cost({"a": 10.0, "b": 5.0}, rows, 2, 1)
    assert (
        r["passed"]
        and r["value"]["llm_cost_per_thread_usd"] == 0.1
        and r["value"]["llm_cost_per_draft_usd"] == 0.1
    )
    assert not mt.speed_cost({"a": 200.0}, [], 1, 1)["passed"]


def test_speed_cost_reports_scoring_calls_and_scope():
    r = mt.speed_cost({"run_cycle": 100.0, "w1": 70.0}, [], 1, 1, scoring_phases={"score_s9_chat_qa": 20.0})
    v = r["value"]
    assert r["passed"] and v["total_seconds"] == 170.0 and v["cycle_only_seconds"] == 100.0
    assert v["with_scoring_calls_seconds"] == 190.0 and v["within_limit_including_scoring_calls"] is False
    assert r["scoring_phases"] == {"score_s9_chat_qa": 20.0}


def test_d4_d5_check():
    person = {("a", 1): "P1", ("b", 2): "P2", ("c", 3): "P3", ("d", 4): "P3"}
    truth = [
        {"case": "D5", "true_person_id_a": "P1", "true_person_id_b": "P2", "expected": "separate_no_review"},
        {"case": "D4", "true_person_id_a": "P3", "true_person_id_b": "", "expected": "separate_pending_review"},
    ]
    pred = {("a", 1): 10, ("b", 2): 11, ("c", 3): 12, ("d", 4): 13}
    ok = mt.d4_d5_check(truth, person, pred, {frozenset({12, 13})})
    assert ok["passed"] and ok["value"]["d5_separate_and_not_reviewed"] == 1
    merged = mt.d4_d5_check(truth, person, {**pred, ("b", 2): 10}, {frozenset({12, 13})})
    assert not merged["passed"] and merged["failures"][0]["shared"] == 1
    reviewed = mt.d4_d5_check(truth, person, pred, {frozenset({12, 13}), frozenset({10, 11})})
    assert not reviewed["passed"]
    unlinked = mt.d4_d5_check(truth, person, pred, set())
    assert not unlinked["passed"]
