"""MCP server: the ten tools, called directly (not over stdio), and the server's tool list."""

from __future__ import annotations

import asyncio

import pytest
from mcp_server import tools
from mcp_server.server import build_server

from app.models import Action, AuditLog, Contact, Sender
from app.tenancy import add, tq

EXPECTED = {
    "search_contacts",
    "get_pipeline",
    "get_deal_timeline",
    "pipeline_changes",
    "list_pending_actions",
    "approve_action",
    "reject_action",
    "run_workflow",
    "suppress_contact",
    "sender_health",
}


@pytest.fixture()
def seeded(db, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "outbox"))
    add(db, Sender(key="alexa", name="Alexa", domain="a.example", domains=["a.example"], channel="apollo"))
    c = add(
        db,
        Contact(
            email_norm="ann@lab.example",
            first_name="Ann",
            tier=2,
            deal_type="OTI",
            sender_key="alexa",
            primary_platform="apollo",
            bucket_key="OTI|T2|Leads|alexa|apollo|intro",
        ),
    )
    db.flush()
    a1 = add(db, Action(contact_id=c.id, type="enrol", key=c.bucket_key, tier=2, workflow="W1"))
    a2 = add(db, Action(contact_id=c.id, type="task", key="follow_up", tier=2, workflow="W1"))
    db.commit()
    return {"contact": c.id, "a1": a1.id, "a2": a2.id}


def audits(db):
    db.expire_all()
    return [a for a in db.scalars(tq(AuditLog, AuditLog.entity == "mcp_tool")).all()]


def test_server_lists_ten_tools():
    server = build_server()
    listed = asyncio.run(server.list_tools())
    assert {t.name for t in listed} == EXPECTED and len(listed) == 10
    schema = next(t for t in listed if t.name == "approve_action").input_schema
    assert "db" not in schema["properties"] and "action_id" in schema["properties"]


def test_read_tools_and_audit_actor(db, seeded):
    assert [r["email"] for r in tools.search_contacts(tier=2)] == ["ann@lab.example"]
    assert tools.get_pipeline()["total"] == 0
    assert tools.pipeline_changes(since="2020-01-01") == []
    pending = tools.list_pending_actions(workflow="W1")
    assert len(pending) == 2
    assert tools.get_deal_timeline(deal_id=999) == {"error": "deal 999 not found"}
    rows = audits(db)
    assert {r.actor for r in rows} == {"claude"}
    assert {r.entity_id for r in rows} >= {"search_contacts", "get_pipeline", "list_pending_actions"}


def test_approve_reject_use_actor_claude_and_guards(db, seeded):
    out = tools.approve_action(action_id=seeded["a1"])
    assert out["status"] == "executed" and out["decided_by"] == "claude"
    assert tools.reject_action(action_id=seeded["a2"], reason="later")["status"] == "rejected"
    assert "error" in tools.approve_action(action_id=seeded["a1"])  # already executed -> error, no crash
    # a second enrol is blocked by the same guards as the web app (G3)
    c = db.get(Contact, seeded["contact"])
    again = add(db, Action(contact_id=c.id, type="enrol", key=c.bucket_key, tier=2, workflow="W2"))
    db.commit()
    assert tools.approve_action(action_id=again.id)["blocked_guard"] == "G3"


def test_suppress_and_sender_health(db, seeded):
    out = tools.suppress_contact(email="ann@lab.example")
    assert out["suppressed"] and out["contact_id"] == seeded["contact"]
    db.expire_all()
    assert db.get(Contact, seeded["contact"]).status == "suppressed"
    health = tools.sender_health()
    assert health["senders"][0]["key"] == "alexa" and "thresholds" in health
    mine = [r for r in audits(db) if r.entity_id == "suppress_contact"]
    assert mine and mine[0].actor == "claude"


def test_run_workflow_unknown_name_returns_error(db, seeded):
    assert "error" in tools.run_workflow(name="W9")
