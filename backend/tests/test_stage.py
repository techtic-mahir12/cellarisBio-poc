"""M2 stage inference: hand-written threads per stage, ambiguity, grounding, transition guard, date rules.
All threads are SYNTHETIC and written for this test (generic wording)."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.engine import stage as st
from app.engine.types import RawMessage, RawThread
from app.models import Contact, Deal, EmailMessage, StageChange
from app.tenancy import add, tq

AS_OF = date(2026, 3, 1)


def thread(tid, msgs, email="ana@bio.example"):
    out = []
    for i, (direction, days_ago, body, *rest) in enumerate(msgs, 1):
        out.append(
            RawMessage(
                message_id=f"{tid}-m{i}",
                thread_id=tid,
                sender="x",
                to="y",
                sent_at=datetime.combine(AS_OF, datetime.min.time()) - timedelta(days=days_ago),
                direction={"in": "inbound", "out": "outbound"}[direction],
                subject="s",
                body=body,
                automated=bool(rest and rest[0]),
            )
        )
    return RawThread(thread_id=tid, contact_email=email, subject="Subject", messages=out)


INTRO = ("out", 20, "Hello Ana, we make tools for 3D cell culture. Would a short intro help?")


@pytest.fixture()
def contact(db):
    c = add(db, Contact(email_norm="ana@bio.example", first_name="Ana", last_name="Ruiz"))
    db.flush()
    return c


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(st, "_llm", lambda: SimpleNamespace(available=lambda: False, mode=lambda: "offline"))


def run(db, th):
    rep = st.process_threads(db, [th], AS_OF)
    deal = db.scalars(tq(Deal, Deal.thread_ref == th.thread_id)).one()
    return rep, deal


CASES = {
    "Leads": [INTRO, ("out", 10, "Following up on my note.")],
    "Qualify": [
        INTRO,
        ("in", 15, "Thanks. We are interested in this for our oncology project and have budget."),
    ],
    "Sign CDA": [
        INTRO,
        ("in", 15, "We are looking at this for our project."),
        ("in", 10, "Could you send your confidentiality agreement so legal can review it?"),
    ],
    "Proposal": [
        INTRO,
        ("in", 15, "We are interested for our screening project."),
        ("out", 8, "Please find attached our proposal for the screening work."),
    ],
    "Negotiate": [
        INTRO,
        ("in", 18, "We are interested for our screening project."),
        ("out", 12, "Please find attached our proposal and quote."),
        ("in", 5, "Thanks for the quote. The pricing is above budget, can you offer a discount?"),
    ],
    "Win": [
        INTRO,
        ("out", 20, "Please find attached our proposal."),
        ("in", 3, "We are pleased to accept the proposal. Our purchase order number is 4412."),
    ],
    "Lose": [
        INTRO,
        ("out", 20, "Please find attached our proposal."),
        ("in", 3, "We have decided to go with another vendor for this project."),
    ],
}


@pytest.mark.parametrize("expected", list(CASES))
def test_stage_per_hand_written_thread(db, contact, expected):
    rep, deal = run(db, thread(f"T-{expected[:3]}", CASES[expected]))
    assert deal.stage == expected, db.scalars(tq(StageChange)).all()
    assert rep.deals == 1
    ch = [c for c in db.scalars(tq(StageChange, StageChange.deal_id == deal.id)) if c.to_stage == expected]
    if expected != "Leads":
        assert ch and ch[-1].status == "applied" and ch[-1].method == "rule" and ch[-1].evidence_json
        msgs = list(db.scalars(tq(EmailMessage, EmailMessage.deal_id == deal.id)))
        assert st.check_grounding(ch[-1].evidence_json, msgs)
        assert "llm_mode=offline" in ch[-1].reason


def test_leads_when_no_inbound_non_automated(db, contact):
    th = thread("T-auto", [INTRO, ("in", 5, "I am out of the office until Monday.", True)])
    _, deal = run(db, th)
    assert deal.stage == "Leads" and deal.last_inbound_at is None


def test_ambiguous_thread_goes_to_review(db, contact):
    th = thread(
        "T-amb",
        [
            INTRO,
            ("in", 15, "We are interested in this for our project."),
            ("in", 4, "Not sure about the budget, it depends on funding. Let's revisit at some point."),
        ],
    )
    _, deal = run(db, th)
    ch = db.scalars(tq(StageChange, StageChange.deal_id == deal.id, StageChange.status == "review")).all()
    assert deal.ambiguous and deal.in_review and ch and ch[-1].ambiguous
    assert ch[-1].confidence < 0.7


def test_fabricated_quote_fails_grounding(db, contact, monkeypatch):
    th = thread("T-fab", [INTRO, ("in", 5, "We are interested in this for our project.")])
    fake = st.StageResult(
        "Qualify",
        [{"message_id": "T-fab-m2", "quote": "we will sign the contract tomorrow"}],
        0.95,
        False,
        "fabricated",
        "llm",
    )
    msgs = th.messages
    assert st.check_grounding(fake.evidence, msgs) is False
    monkeypatch.setattr(st, "infer_stage", lambda *a, **k: fake)
    _, deal = run(db, th)
    ch = db.scalars(tq(StageChange, StageChange.deal_id == deal.id, StageChange.status == "review")).one()
    assert "grounding" in ch.reason and deal.stage == "Leads" and deal.in_review


def test_grounding_ignores_quoted_forwarded_and_signature():
    body = "Thanks for the update.\n> we want the proposal now\n--\nBest\n"
    body2 = "Hello\n---------- Forwarded message ---------\nWe accept the proposal"
    body3 = "Hello there\n-- \nWe will pay in full"
    for b, q in (
        (body, "we want the proposal now"),
        (body2, "We accept the proposal"),
        (body3, "We will pay"),
    ):
        m = SimpleNamespace(message_id="m1", body=b)
        assert st.check_grounding([{"message_id": "m1", "quote": q}], [m]) is False
    ok = SimpleNamespace(message_id="m1", body="Thanks for the update.\n> old\nWe are interested.")
    assert st.check_grounding([{"message_id": "m1", "quote": "We are interested."}], [ok]) is True
    assert st.check_grounding([{"message_id": "nope", "quote": "x"}], [ok]) is False


def test_forbidden_transition_win_without_evidence(db, contact, monkeypatch):
    res = st.StageResult("Win", [], 0.95, False, "no evidence", "llm")
    assert st.check_transition("Leads", res, True)[0] == "review"
    assert st.check_transition("Negotiate", st.StageResult("Win", [], 0.95), True)[0] == "review"
    assert st.check_transition("Leads", st.StageResult("Silent", [], 0.99), True)[0] == "rejected"
    jump = st.StageResult("Proposal", [], 0.95)
    assert st.check_transition("Leads", jump, True)[0] == "review"  # more than two stages forward
    assert st.check_transition("Qualify", jump, True)[0] == "applied"
    monkeypatch.setattr(st, "infer_stage", lambda *a, **k: res)
    th = thread("T-forb", [INTRO, ("in", 5, "Thanks, will think about it.")])
    _, deal = run(db, th)
    ch = db.scalars(tq(StageChange, StageChange.deal_id == deal.id, StageChange.status == "review")).one()
    assert deal.stage == "Leads" and "explicit evidence" in ch.reason


def test_silent_by_date(db, contact):
    th = thread(
        "T-sil",
        [
            INTRO,
            ("in", 130, "We are interested in this for our project."),
            ("out", 120, "Great, sending details."),
            ("out", 70, "Checking in."),
        ],
    )
    _, deal = run(db, th)
    assert deal.stage == "Silent"
    last = db.scalars(tq(StageChange, StageChange.deal_id == deal.id).order_by(StageChange.id.desc())).first()
    assert last.method == "rule" and last.from_stage == "Qualify" and "as_of" in last.reason
    run(db, th)  # idempotent
    assert db.scalars(tq(Deal)).all().__len__() == 1
    assert len(db.scalars(tq(StageChange, StageChange.to_stage == "Silent")).all()) == 1


def test_not_silent_inside_60_days(db, contact):
    th = thread(
        "T-nsil", [INTRO, ("in", 59, "We are interested in this for our project."), ("out", 30, "ok")]
    )
    assert run(db, th)[1].stage == "Qualify"


def test_old_client_by_date(db, contact):
    th = thread(
        "T-old",
        [
            INTRO,
            ("out", 500, "Please find attached our proposal."),
            ("in", 400, "We are pleased to accept the proposal. Purchase order number 77 attached."),
        ],
    )
    _, deal = run(db, th)
    assert deal.stage == "Old clients"


def test_recent_win_is_not_old(db, contact):
    assert run(db, thread("T-win2", CASES["Win"]))[1].stage == "Win"


def test_unmatched_thread_is_skipped(db):
    rep = st.process_threads(db, [thread("T-x", CASES["Qualify"], email="nobody@nowhere.example")], AS_OF)
    assert rep.skipped_no_contact == ["T-x"] and not db.scalars(tq(Deal)).all()


def test_plus_tag_matches_contact(db, contact):
    rep = st.process_threads(db, [thread("T-p", CASES["Qualify"], email="Ana+x@Bio.example")], AS_OF)
    assert rep.deals == 1


def test_llm_path_and_failure_fallback(db, contact, monkeypatch):
    calls = []

    def call_json(purpose, system, prompt, schema_hint, db=None, images=None):
        calls.append(purpose)
        return {
            "stage": "Qualify",
            "evidence": [{"message_id": "T-l-m2", "quote": "We are interested"}],
            "confidence": 0.9,
            "ambiguous": False,
            "reason": "stub",
        }

    fake = SimpleNamespace(available=lambda: True, mode=lambda: "stub", call_json=call_json)
    monkeypatch.setattr(st, "_llm", lambda: fake)
    th = thread("T-l", [INTRO, ("in", 5, "We are interested in this.")])
    res = st.infer_stage(th.messages, "Leads", None)
    assert calls == ["stage_inference"] and res.method == "llm" and res.stage == "Qualify"
    _, deal = run(db, th)
    ch = db.scalars(tq(StageChange, StageChange.deal_id == deal.id, StageChange.to_stage == "Qualify")).one()
    assert ch.method == "llm" and "llm_mode=stub" in ch.reason

    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(fake, "call_json", boom)
    res = st.infer_stage(th.messages, "Leads", None)
    assert res.method == "rule" and "offline fallback" in res.reason


def test_win_probability(db, contact):
    deal = Deal(contact_id=contact.id, stage="Negotiate", deal_type="OTI")
    few = thread("T-w1", [INTRO, ("in", 5, "hi")]).messages
    assert st.win_probability(deal, few, [], AS_OF) == (None, {"reason": "insufficient data"})
    msgs = thread("T-w2", CASES["Negotiate"]).messages
    p, inputs = st.win_probability(deal, msgs, [], AS_OF)
    assert p is not None and 0 < p < 1 and inputs["base_rate"] == 0.65 and inputs["days_multiplier"] == 1.1
    _, deal2 = run(db, thread("T-w3", CASES["Negotiate"]))
    assert deal2.win_prob and deal2.win_prob_inputs["stage"] == "Negotiate"
