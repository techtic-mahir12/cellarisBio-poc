"""One short test per endpoint (TestClient on a hand-seeded SYNTHETIC DB; slow modules are monkeypatched)."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import services
from app.main import app
from app.models import (
    Action,
    Contact,
    Deal,
    Draft,
    EmailMessage,
    EmailThread,
    Sender,
    StageChange,
)
from app.tenancy import add

BUCKET = "OTI|T2|Leads|alexa|apollo|reply_followup"


@pytest.fixture()
def client(db, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    return TestClient(app)


@pytest.fixture()
def seeded(db):
    for key, channel in (("elmar", "outlook"), ("alexa", "apollo"), ("amanda", "instantly")):
        add(
            db,
            Sender(
                key=key,
                name=key.title(),
                domain=f"{key}.example",
                domains=[f"{key}.example"],
                channel=channel,
            ),
        )
    ann = add(
        db,
        Contact(
            email_norm="ann@lab.example",
            first_name="Ann",
            last_name="Lee",
            tier=2,
            deal_type="OTI",
            sender_key="alexa",
            primary_platform="apollo",
            bucket_key=BUCKET,
            icp_score=70,
        ),
    )
    sup = add(
        db,
        Contact(
            email_norm="sue@lab.example",
            first_name="Sue",
            last_name="Ng",
            tier=2,
            status="suppressed",
            sender_key="alexa",
            primary_platform="apollo",
            bucket_key=BUCKET,
        ),
    )
    dan = add(
        db,
        Contact(
            email_norm="dan@lab.example",
            first_name="Dan",
            last_name="Roe",
            tier=3,
            deal_type="OTI",
            sender_key="elmar",
            primary_platform="outlook",
        ),
    )
    db.flush()
    deal = add(db, Deal(contact_id=dan.id, thread_ref="T1", deal_type="OTI", stage="Proposal", win_prob=0.4))
    db.flush()
    add(db, EmailThread(deal_id=deal.id, thread_id="T1", subject="Proposal"))
    add(
        db,
        EmailMessage(
            deal_id=deal.id,
            thread_id="T1",
            message_id="T1-m1",
            sender="dan@lab.example",
            sent_at=datetime(2026, 2, 1),
            direction="inbound",
            body="Please send the proposal.",
        ),
    )
    add(
        db,
        StageChange(
            deal_id=deal.id,
            from_stage="Qualify",
            to_stage="Proposal",
            confidence=0.9,
            method="rule",
            evidence_json=[{"message_id": "T1-m1", "quote": "send the proposal"}],
        ),
    )
    a1 = add(
        db,
        Action(
            contact_id=ann.id,
            type="enrol",
            key=BUCKET,
            tier=2,
            workflow="W1",
            reason="why",
            payload_json={"sender_key": "alexa", "channel": "apollo"},
        ),
    )
    a2 = add(db, Action(contact_id=sup.id, type="enrol", key=BUCKET, tier=2, workflow="W1"))
    a3 = add(db, Action(contact_id=dan.id, deal_id=deal.id, type="draft", key="elmar", tier=3, workflow="W3"))
    db.flush()
    add(db, Draft(action_id=a3.id, voice="elmar", subject="Hi", body="Dear Dan", folder="outlook_drafts"))
    db.commit()
    return {
        "ann": ann.id,
        "sup": sup.id,
        "dan": dan.id,
        "deal": deal.id,
        "a1": a1.id,
        "a2": a2.id,
        "a3": a3.id,
    }


def test_cycles(client, monkeypatch):
    monkeypatch.setattr(services, "run_cycle", lambda db, d=None, t="button": {"trigger": t, "counts": {}})
    r = client.post("/api/cycles", json={"trigger": "test"})
    assert r.status_code == 200 and r.json()["trigger"] == "test"
    assert client.post("/api/cycles").status_code == 200


def test_contacts_list_and_detail(client, seeded):
    rows = client.get("/api/contacts", params={"tier": 3}).json()
    assert [r["email"] for r in rows] == ["dan@lab.example"]
    one = client.get(f"/api/contacts/{seeded['ann']}").json()
    assert one["scores"]["icp"] == 70 and one["suppression"]["suppressed"] is False
    assert client.get(f"/api/contacts/{seeded['sup']}").json()["suppression"]["suppressed"] is True
    assert client.get("/api/contacts/9999").status_code == 404


def test_deals_list_pipeline_and_detail(client, seeded):
    assert [d["stage"] for d in client.get("/api/deals").json()] == ["Proposal"]
    board = client.get("/api/deals", params={"view": "pipeline"}).json()
    assert board["counts"]["Proposal"] == 1 and board["matrix"]["Proposal"] == {"OTI": 1}
    d = client.get(f"/api/deals/{seeded['deal']}").json()
    assert d["thread"]["messages"][0]["evidence_quotes"] == ["send the proposal"]
    assert d["stage_history"][0]["to_stage"] == "Proposal" and d["drafts"][0]["subject"] == "Hi"
    assert client.get("/api/deals/9999").status_code == 404


def test_deal_and_contact_pages_name_the_organisation_and_the_sequence(client, seeded, db):
    from app.models import Enrollment, Organization, SequenceBucket

    org = add(db, Organization(name="Roe Lab", domain="lab.example"))
    bucket = add(
        db,
        SequenceBucket(
            key=BUCKET, deal_type="OTI", tier=2, stage="Leads", sender_id="alexa", platform="apollo"
        ),
    )
    db.flush()
    db.get(Contact, seeded["dan"]).org_id = org.id
    add(db, Enrollment(contact_id=seeded["dan"], bucket_id=bucket.id, platform="apollo", status="active"))
    db.commit()
    assert client.get("/api/deals").json()[0]["organization"] == "Roe Lab"  # the pipeline card shows it
    d = client.get(f"/api/deals/{seeded['deal']}").json()
    assert d["organization"] == "Roe Lab" and d["enrolments"][0]["bucket_key"] == BUCKET
    assert client.get(f"/api/contacts/{seeded['dan']}").json()["enrolments"][0]["bucket_key"] == BUCKET
    # an enrolment imported from a platform campaign is named by the campaign, not its platform id
    from app.models import Campaign

    add(db, Campaign(external_id="seq9", platform="apollo", kind="sequence", name="OTI intro"))
    b2 = add(db, SequenceBucket(key="campaign|apollo|seq9", deal_type="OTI", tier=1, stage="Leads",
                                sender_id="", platform="apollo"))
    db.flush()
    add(db, Enrollment(contact_id=seeded["dan"], bucket_id=b2.id, platform="apollo", status="done"))
    db.commit()
    rows = client.get(f"/api/contacts/{seeded['dan']}").json()["enrolments"]
    assert [r["campaign_name"] for r in rows] == [None, "OTI intro"]


def test_actions_list_filter(client, seeded):
    rows = client.get("/api/actions", params={"status": "proposed"}).json()
    assert len(rows) == 3 and rows[0]["contact"]["email"] == "ann@lab.example"
    assert [r["id"] for r in client.get("/api/actions", params={"workflow": "W3"}).json()] == [seeded["a3"]]
    assert client.get("/api/actions", params={"sender": "elmar"}).json()[0]["draft"]["voice"] == "elmar"


def test_approve_executes_then_conflicts(client, seeded, db):
    r = client.post(f"/api/actions/{seeded['a1']}/approve", json={"actor": "user"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "executed" and body["decided_by"] == "user"
    assert client.post(f"/api/actions/{seeded['a1']}/approve").status_code == 409
    assert client.post("/api/actions/9999/approve").status_code == 404


def test_approve_blocked_for_suppressed(client, seeded):
    body = client.post(f"/api/actions/{seeded['a2']}/approve").json()
    assert body["status"] == "blocked" and body["blocked_guard"] == "G1"
    audit = client.get("/api/audit", params={"q": "blocked"}).json()
    assert any(a["event"] == "blocked" for a in audit)


def test_reject_and_edit(client, seeded):
    r = client.put(f"/api/actions/{seeded['a3']}", json={"subject": "New subject", "reason": "edited"})
    assert (
        r.status_code == 200
        and r.json()["draft"]["subject"] == "New subject"
        and r.json()["reason"] == "edited"
    )
    r = client.post(f"/api/actions/{seeded['a3']}/reject", json={"reason": "not now"})
    assert r.json()["status"] == "rejected"
    assert client.put(f"/api/actions/{seeded['a3']}", json={"reason": "x"}).status_code == 409
    assert client.post(f"/api/actions/{seeded['a3']}/reject").status_code == 409


def test_workflow_run(client, monkeypatch):
    assert client.post("/api/workflows/W9/run").status_code == 404
    monkeypatch.setattr(
        services, "run_workflow", lambda db, n, d=None, p=None, actor="user": {"workflow": n, "p": p}
    )
    r = client.post("/api/workflows/W2/run", json={"params": {"a": 1}})
    assert r.json() == {"workflow": "W2", "p": {"a": 1}}


def test_conference_upload_offline_is_an_error_object(client, monkeypatch):
    monkeypatch.setattr(services, "_vision_available", lambda: False)
    r = client.post("/api/conference/uploads", files={"file": ("card.png", b"\x89PNG", "image/png")})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False and body["error"]["code"] == "needs_vision_llm" and body["stored_ref"]
    # the page shows this message as is: say what happened, in plain words
    assert body["needs_vision_llm"] is True and "vision LLM" in body["message"]
    assert body["filename"] == "card.png"


def test_chat(client, monkeypatch):
    monkeypatch.setattr(
        services,
        "chat",
        lambda db, sid, text: {
            "text": "hi",
            "sources": [],
            "in_scope": True,
            "escalated": False,
            "lead": {},
            "session_id": 1,
        },
    )
    assert client.post("/api/chat", json={"text": "What is OTI?"}).json()["session_id"] == 1
    assert client.post("/api/chat", json={"text": ""}).status_code == 422


def test_suppressions_stop_outreach(client, seeded, db):
    r = client.post("/api/suppressions", json={"email": "ANN@lab.example", "reason": "manual"})
    assert r.status_code == 200 and r.json()["suppressed"] is True and r.json()["contact_id"] == seeded["ann"]
    assert client.get(f"/api/contacts/{seeded['ann']}").json()["status"] == "suppressed"
    assert client.post(f"/api/actions/{seeded['a1']}/approve").json()["blocked_guard"] == "G1"
    assert client.post("/api/suppressions", json={"reason": "x"}).status_code == 422


def test_dashboard_and_filters(client, seeded):
    body = client.get("/api/dashboard", params={"tier": 3, "date_from": "2026-01-01"}).json()
    assert body["metrics"]["unique_contacts"] == 1 and body["errors"] == []
    assert set(body["metrics"]) == {
        "unique_contacts",
        "pipeline_by_stage",
        "campaign_delivery",
        "webinar",
        "chatbot",
    }


def test_senders_health(client, seeded):
    body = client.get("/api/senders/health").json()
    assert {s["key"] for s in body["senders"]} == {"elmar", "alexa", "amanda"}
    assert body["thresholds"]["complaint_rate"] == 0.003


def test_audit_search(client, seeded):
    client.post("/api/suppressions", json={"email": "zed@lab.example"})
    rows = client.get("/api/audit", params={"q": "zed@lab", "limit": 5}).json()
    assert rows and rows[0]["event"] == "suppressed" or any(r["entity_id"] == "zed@lab.example" for r in rows)


def test_approve_all_and_attempt_action(db, seeded, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    res = services.approve_all(db, actor="user")
    assert res["processed"] == 3 and res["blocked"] == 1 and res["executed"] == 2
    tier3 = services.attempt_action(db, "dan@lab.example", "send", "elmar", "outlook")
    assert tier3["allowed"] is False and tier3["guard"] == "G2" and tier3["action_id"]
    missing = services.attempt_action(db, "nobody@x.example", "send", "alexa", "apollo")
    assert missing["allowed"] is False and missing["action_id"] is None
    assert db.get(Action, tier3["action_id"]).status == "blocked"


def test_wrong_dataset_dir_falls_back_to_the_supplied_test_data(monkeypatch):
    from app import services

    ext = services.REPO_ROOT / "data" / "ext"
    monkeypatch.setenv("DATASET_DIR", "../data/does-not-exist")
    got = services.default_dataset_dir()
    if (ext / "test" / "fixtures").is_dir():
        assert got == ext / "test"
    monkeypatch.setenv("DATASET_DIR", str(ext / "dev"))
    if (ext / "dev" / "fixtures").is_dir():
        assert services.default_dataset_dir() == (ext / "dev").resolve()


def test_tier2_review_toggle_is_stored_and_read_back(client):
    assert client.get("/api/settings/review").json()["tier2_review"] is True
    r = client.put("/api/settings/review", json={"tier2_review": False})
    assert r.status_code == 200 and r.json()["tier2_review"] is False
    assert client.get("/api/settings/review").json()["tier2_review"] is False
