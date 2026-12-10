"""Workflows W1-W5 on the tiny SYNTHETIC dataset: expected action identities (workflow, email, type, key)."""

from __future__ import annotations

import pytest
from test_cycle import build_tiny_dataset, needs_deps

from app import services
from app.engine import workflows
from app.models import Action, Contact, Draft, Suppression
from app.tenancy import tq

pytestmark = needs_deps


@pytest.fixture()
def ready(db, tmp_path):
    ds = build_tiny_dataset(tmp_path)
    services.run_cycle(db, ds)
    return db, ds


def identities(db, wf: str) -> set[tuple[str, str, str]]:
    emails = {c.id: c.email_norm for c in db.scalars(tq(Contact))}
    return {(emails[a.contact_id], a.type, a.key) for a in db.scalars(tq(Action, Action.workflow == wf))}


def test_w1_apollo_instantly(ready):
    db, ds = ready
    out = workflows.run_workflow(db, "W1", ds)
    ids = identities(db, "W1")
    assert out["top_ranked"] == ["bob.stone@bio-b.example", "anna.lee@uni-a.example"]  # 3 x reply + clicks
    for email in ("bob.stone@bio-b.example", "anna.lee@uni-a.example"):
        assert (email, "task", "follow_up") in ids and (email, "linkedin_task", "linkedin") in ids
    assert ("bob.stone@bio-b.example", "draft", "elmar") in ids  # Tier 2 only
    assert ("anna.lee@uni-a.example", "draft", "elmar") not in ids
    assert not [i for i in ids if i[0] in ("carol.diaz@pharma-c.example", "dave.moss@cro-d.example")]
    assert all(i[2] for i in ids if i[1] == "enrol")  # bucket key present
    assert all(a.status == "proposed" for a in db.scalars(tq(Action, Action.workflow == "W1")))


def test_w1_is_duplicate_free(ready):
    db, ds = ready
    first = workflows.run_workflow(db, "apollo_instantly", ds)
    second = workflows.run_workflow(db, "W1", ds)
    assert first["created"] > 0 and second["created"] == 0
    assert second["duplicates_skipped"] == first["created"]


def test_w2_ses_followup(ready):
    db, ds = ready
    workflows.run_workflow(db, "ses_campaign", ds)
    assert identities(db, "W2") == {("erin.park@uni-e.example", "enrol", "ses_followup|ses_1|apollo")}


def test_w3_webinar(ready):
    db, ds = ready
    out = workflows.run_workflow(db, "W3", ds)
    ids = identities(db, "W3")
    assert {i[0] for i in ids if i[1] == "enrol"} == {
        "frank.ray@uni-f.example",
        "gina.holt@bio-g.example",
        "hank.wu@bio-h.example",
    }
    assert ("hank.wu@bio-h.example", "task", "qa_follow_up") in ids
    assert ("hank.wu@bio-h.example", "draft", "elmar") in ids
    assert (out["attendees"], out["no_shows"], out["qa_askers"]) == (2, 1, 1)
    draft = db.scalars(tq(Draft)).first()
    assert draft is not None and draft.voice == "elmar"


def test_w4_conference_rows(ready):
    db, ds = ready
    out = workflows.run_workflow(db, "W4", ds)
    ids = identities(db, "W4")
    assert out["suppressed_rows"] == 1
    assert not [i for i in ids if i[0] == "carol.diaz@pharma-c.example"]  # U5: no action
    assert ("dave.moss@cro-d.example", "draft", "elmar") in ids  # Tier 3: draft, no enrol
    assert not [i for i in ids if i[0] == "dave.moss@cro-d.example" and i[1] == "enrol"]
    ivan = [i for i in ids if i[0] == "ivan.petrov@uni-i.example"]
    assert len(ivan) == 1 and ivan[0][1] == "enrol" and ivan[0][2].endswith("|conference")
    assert db.scalars(tq(Suppression, Suppression.email_norm == "carol.diaz@pharma-c.example")).first()


def test_w5_chatbot(ready):
    db, ds = ready
    workflows.run_workflow(db, "chatbot", ds)
    ids = identities(db, "W5")
    jane = "jane.quill@uni-j.example"
    assert (jane, "task", "escalation") in ids and (jane, "task", "chatbot_followup") in ids
    enrol = [i for i in ids if i[0] == jane and i[1] == "enrol"]
    assert len(enrol) == 1 and enrol[0][2].endswith("|chatbot_lead")


def test_unknown_workflow_is_not_found(db):
    with pytest.raises(services.NotFound):
        services.run_workflow(db, "W9")


def test_w4_picks_up_an_uploaded_card_and_drafts_for_a_tier3_match(ready, monkeypatch):
    """A card photo of an existing Tier 3 contact leads to a supervised draft, not an enrolment."""
    from app import llm

    db, ds = ready
    monkeypatch.setattr(services, "default_dataset_dir", lambda: ds)
    llm.set_stub(
        lambda purpose, system, prompt: {
            "name": "Dave Moss", "affiliation": "Moss CRO", "email": "dave.moss@cro-d.example",
            "research_topic": "kinase profiling", "confidence": {"name": 1, "affiliation": 1, "email": 1,
                                                                   "research_topic": 1},
        }
    )
    try:
        out = services.upload_conference(db, "card.png", b"\x89PNG\r\n\x1a\n")
    finally:
        llm.set_stub(None)
    assert out["ok"] and out["matched_contact_id"]
    ids = identities(db, "W4")
    assert ("dave.moss@cro-d.example", "draft", "elmar") in ids
    assert not [i for i in ids if i[0] == "dave.moss@cro-d.example" and i[1] == "enrol"]
    again = workflows.run_workflow(db, "W4", ds, {"uploads_only": True})
    assert again["created"] == 0  # the lead is marked done
