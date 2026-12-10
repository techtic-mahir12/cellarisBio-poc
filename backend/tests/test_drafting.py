"""M6 drafting tests: style card, grounding checker (good and bad drafts), retry-then-template, folders."""
# ruff: noqa: E501

from datetime import datetime

import pytest

from app.engine import drafting
from app.models import Contact, Deal, EmailMessage, Organization
from app.tenancy import add

THREAD = [
    {"id": "T1-m1", "subject": "OTI pilot", "body": "Hi Elmar, thanks for the OTI webinar on 3 March 2026. "
     "We study T cell exhaustion at Acme Biosciences and would like to discuss a pilot."},
    {"id": "T1-m2", "subject": "Re: OTI pilot", "body": "Happy to talk. What sample numbers do you have?"},
]
CONTACT = {"first_name": "Maria", "last_name": "Lopez", "organisation": "Acme Biosciences",
           "research_focus": "T cell exhaustion", "title": "Senior Scientist"}
GOOD = {
    "subject": "Re: OTI pilot",
    "body": "Hi Maria,\n\nThank you for your last message about the pilot. We could run OTI on your T cell "
            "exhaustion samples. Would a short call next week suit you?\n\nBest regards,\nElmar",
    "cited_message_ids": ["T1-m1"],
    "facts_used": ["T cell exhaustion"],
}


def check(draft, deal_type="OTI", **over):
    return drafting.check_grounding({**GOOD, **draft, **over}, THREAD, CONTACT, [], deal_type)


def test_good_draft_passes_including_dates_from_thread():
    assert check({}) == []
    assert check({"body": GOOD["body"].replace("pilot.", "pilot after the webinar on 3 March 2026.")}) == []


def test_invented_paper_rejected():
    bad = GOOD["body"].replace("We could", 'I enjoyed your paper "Exhaustion dynamics in CAR T cells" in Nature (2023). We could')
    errs = check({"body": bad})
    assert any("quoted phrase" in e for e in errs)
    assert any("'Nature'" in e for e in errs) and any("2023" in e for e in errs)


def test_wrong_product_rejected():
    body = GOOD["body"].replace("OTI", "MICRO-TAG® Reagents")
    assert any("wrong product" in e for e in check({"body": body}))
    mt = check({"body": body, "subject": "Re: pilot"}, deal_type="MT_REAGENTS")
    assert not any("wrong product" in e for e in mt)
    assert any("wrong product" in e for e in check({"body": GOOD["body"] + " OTI too."}, deal_type="MT_SERVICES"))


def test_wrong_name_and_invented_name_rejected():
    assert any("greeting" in e for e in check({"body": GOOD["body"].replace("Hi Maria", "Hi Michael")}))
    errs = check({"body": GOOD["body"].replace("We could", "Dr. Kowalski suggested we could")})
    assert any("Kowalski" in e for e in errs)
    assert any("'Smith'" in e for e in check({"body": GOOD["body"] + "\n\nSee Smith et al for details."}))


def test_bad_citation_and_invented_date_rejected():
    assert any("T9-m9" in e for e in check({"cited_message_ids": ["T9-m9"]}))
    assert any("must cite" in e for e in check({"cited_message_ids": []}))
    assert any("date" in e for e in check({"body": GOOD["body"] + " Our call on 14 May 2026 stands."}))


def test_style_card_from_samples():
    samples = [
        {"subject": f"S{i}", "body": f"Hi Name{i},\n\nThank you for your note. Would a short call next week suit you? "
         f"Happy to share the assay protocol {i}.\n\nBest regards,\nElmar"} for i in range(5)
    ]
    card = drafting.build_style_card(samples)
    assert card["greeting"] == "Hi {first_name},"
    assert card["sign_off"] == "Best regards,\nElmar"
    assert card["length_words"]["min"] <= card["length_words"]["median"] <= card["length_words"]["max"]
    assert len(card["few_shot"]) == 3 and "warm" in card["tone_words"]
    assert any("short call" in p for p in card["typical_phrases"])


# ---------------------------------------------------------------- draft_for
@pytest.fixture()
def setup(db, monkeypatch):
    from app import llm

    monkeypatch.setattr(llm, "available", lambda: False, raising=False)
    org = add(db, Organization(name="Acme Biosciences", domain="acme-bio.org"))
    db.flush()
    c = add(db, Contact(email_norm="maria@acme-bio.org", first_name="Maria", last_name="Lopez", org_id=org.id,
                        research_focus="T cell exhaustion", tier=3, deal_type="OTI"))
    db.flush()
    d = add(db, Deal(contact_id=c.id, deal_type="OTI", stage="Qualify"))
    db.flush()
    for i, m in enumerate(THREAD):
        add(db, EmailMessage(deal_id=d.id, thread_id="T1", message_id=m["id"], sender="x",
                             sent_at=datetime(2026, 3, 4 + i), direction="inbound" if i == 0 else "outbound",
                             body=m["body"]))
    db.flush()
    return c, d


def test_offline_template_tier3_goes_to_outlook_drafts(db, setup):
    c, d = setup
    dr = drafting.draft_for(db, c.id, d.id, "elmar", {"webinar_topic": "T cell imaging with OTI"})
    assert dr.is_template and dr.grounding_ok and dr.folder == "outlook_drafts"
    assert dr.cited_message_ids == ["T1-m1"]
    assert dr.body.startswith("Hi Maria,") and dr.body.rstrip().endswith("Elmar") and "OTI" in dr.body
    assert "MICRO-TAG" not in dr.body
    corp = drafting.draft_for(db, c.id, d.id, "corporate", {})
    assert corp.body.startswith("Dear Maria,") and corp.grounding_ok


def test_tier2_goes_to_queue_and_no_thread_has_no_citation(db, setup):
    c, _ = setup
    c.tier, c.deal_type = 2, "MT_SERVICES"
    dr = drafting.draft_for(db, c.id, None, "elmar", {"poster_title": "Spatial maps of T cell states", "event": "BioConf"})
    assert dr.folder == "queue" and dr.cited_message_ids == [] and dr.grounding_ok
    assert "MICRO-TAG® Services" in dr.body and "Spatial maps of T cell states" in dr.body


def test_llm_retry_then_good(db, setup, monkeypatch):
    from app import llm

    c, d = setup
    bad = {**GOOD, "body": GOOD["body"].replace("Hi Maria", "Hi Michael")}
    prompts = []

    def fake(purpose, system, prompt, schema_hint, db=None, images=None):
        prompts.append(prompt)
        return bad if len(prompts) == 1 else GOOD

    monkeypatch.setattr(llm, "available", lambda: True, raising=False)
    monkeypatch.setattr(llm, "call_json", fake, raising=False)
    dr = drafting.draft_for(db, c.id, d.id, "elmar", {})
    assert len(prompts) == 2 and "wrong name in greeting" in prompts[1]
    assert not dr.is_template and dr.grounding_ok and dr.body == GOOD["body"]


def test_llm_fails_twice_uses_template(db, setup, monkeypatch):
    from app import llm

    c, d = setup
    bad = {**GOOD, "body": GOOD["body"] + ' See "A Made Up Paper" (2019).'}
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True, raising=False)
    monkeypatch.setattr(llm, "call_json", lambda *a, **k: calls.append(1) or bad, raising=False)
    dr = drafting.draft_for(db, c.id, d.id, "elmar", {})
    assert len(calls) == 2 and dr.is_template and dr.grounding_ok
    assert "Made Up Paper" not in dr.body


def test_dry_run_collects_the_llm_request_and_writes_nothing(db, setup, monkeypatch):
    from app import llm
    from app.models import Draft

    c, d = setup
    monkeypatch.setattr(drafting, "_llm_on", lambda: True)
    calls: list = []
    assert drafting.draft_for(db, c.id, d.id, "elmar", {"webinar_topic": "T cell imaging"}, collect=calls) is None
    assert len(calls) == 1 and calls[0][0] == "draft" and "T cell imaging" in calls[0][2]
    assert db.query(Draft).count() == 0
    monkeypatch.setattr(llm, "mode", lambda: "offline")
    assert drafting.prefetch_drafts(db, [(c.id, d.id, "elmar", {})]) == 0
