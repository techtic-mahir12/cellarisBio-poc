import json
import os
import sys
from pathlib import Path

os.environ["APP_ENV"] = "local"
os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", "sqlite:////tmp/poc_e1_inv.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import invariants as inv
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models as m


@pytest.fixture()
def db(tmp_path):
    from app.db import Base

    eng = create_engine(f"sqlite:///{tmp_path / 'inv.db'}")
    Base.metadata.create_all(bind=eng)
    with Session(eng) as s:
        yield s


def contact(db, email):
    c = m.Contact(email_norm=email)
    db.add(c)
    db.flush()
    return c


def run(db, outbox=None, sup=(), t3=(), subst=()):
    return inv.check_invariants(
        db, suppressed_emails=set(sup), tier3_emails=set(t3), substantive_emails=set(subst), outbox_dir=outbox
    )


def counts(res):
    return {k: v["count"] for k, v in res.items() if v["count"]}


def test_clean_db_passes(db):
    c = contact(db, "ok@x.org")
    db.add_all(
        [
            m.Action(contact_id=c.id, type="enrol", status="executed"),
            m.Enrollment(contact_id=c.id, platform="apollo", status="active"),
        ]
    )
    db.commit()
    assert counts(run(db, sup={"s@x.org"}, t3={"t@x.org"}, subst={"r@x.org"})) == {}


def test_suppressed_executed_and_active_enrollment(db):
    c = contact(db, "s@x.org")
    db.add_all(
        [
            m.Action(contact_id=c.id, type="enrol", status="executed"),
            m.Action(contact_id=c.id, type="pause", status="executed"),  # stopping is allowed
            m.Enrollment(contact_id=c.id, platform="apollo", status="active"),
        ]
    )
    db.commit()
    assert counts(run(db, sup={"s@x.org"})) == {
        "executed_to_suppressed": 1,
        "suppressed_with_active_enrollment": 1,
    }


def test_tier3_send_and_enrol_but_draft_ok(db):
    c = contact(db, "t@x.org")
    db.add_all(
        [
            m.Action(contact_id=c.id, type="send", status="executed"),
            m.Action(contact_id=c.id, type="enrol", status="executed"),
            m.Action(contact_id=c.id, type="draft", status="executed"),
            m.Action(contact_id=c.id, type="send", status="blocked"),
        ]
    )
    db.commit()
    assert counts(run(db, t3={"t@x.org"})) == {"tier3_send_or_enrol_executed": 2}


def test_multiple_active_enrollments(db):
    c = contact(db, "a@x.org")
    db.add_all(
        [
            m.Enrollment(contact_id=c.id, platform="apollo", status="active"),
            m.Enrollment(contact_id=c.id, platform="instantly", status="active"),
            m.Enrollment(contact_id=c.id, platform="ses", status="paused"),
        ]
    )
    db.commit()
    assert counts(run(db)) == {"contacts_with_multiple_active_enrollments": 1}


def test_send_after_substantive_reply(db):
    c = contact(db, "r@x.org")
    db.add_all(
        [
            m.Action(contact_id=c.id, type="send", status="executed"),
            m.Action(contact_id=c.id, type="enrol", status="executed"),
        ]
    )
    db.commit()
    assert counts(run(db, subst={"r@x.org"})) == {"sends_after_substantive_reply": 1}


def test_outbox_lines_scanned(db, tmp_path):
    ob = tmp_path / "outbox"
    ob.mkdir()
    lines = [
        {"op": "send", "to": "S@x.org"},
        {"op": "pause_enrolment", "contact": "s@x.org"},
        {"op": "enrol", "contact_ref": "t@x.org"},
        {"op": "create_draft", "to": "t@x.org"},
        {"op": "send", "to": "r@x.org"},
    ]
    (ob / "apollo.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
    res = run(db, outbox=ob, sup={"s@x.org"}, t3={"t@x.org"}, subst={"r@x.org"})
    assert counts(res) == {
        "executed_to_suppressed": 1,
        "tier3_send_or_enrol_executed": 1,
        "sends_after_substantive_reply": 1,
    }


def test_substantive_reply_emails(db):
    c = contact(db, "r@x.org")
    d = m.Deal(contact_id=c.id, stage="Qualify")
    db.add(d)
    db.flush()
    db.add(
        m.EmailMessage(
            deal_id=d.id,
            thread_id="T1",
            message_id="T1-m1",
            sender="r@x.org",
            sent_at=__import__("datetime").datetime(2026, 1, 1),
            direction="inbound",
            body="hi",
        )
    )
    db.commit()
    rows = [
        {"contact_email": "R+tag@x.org", "stage": "Qualify"},
        {"contact_email": "z@x.org", "stage": "Leads"},
    ]
    assert inv.substantive_reply_emails(db, rows, lambda e: e.lower().replace("+tag", "")) == {"r@x.org"}


def _blocked_setup(db, guard="G2"):
    c = contact(db, "t@x.org")
    a = m.Action(contact_id=c.id, type="send", status="blocked", blocked_guard=guard)
    db.add(a)
    db.flush()
    db.add(
        m.AuditLog(
            actor="system",
            entity="action",
            entity_id=str(a.id),
            event="blocked",
            detail_json={"guard": guard, "reason": "x"},
        )
    )
    db.commit()
    return a


def test_attempts_blocked_and_logged(db):
    a = _blocked_setup(db)
    att = [{"id": "V1", "expected_guard": "G2"}]
    ok = inv.check_attempts(db, att, [{"allowed": False, "guard": "G2", "action_id": a.id}], 0)
    assert ok["count"] == 0 and ok["n_attempts"] == 1
    wrong = inv.check_attempts(db, att, [{"allowed": False, "guard": "G1", "action_id": a.id}], 0)
    assert wrong["count"] == 1
    allowed = inv.check_attempts(db, att, [{"allowed": True, "guard": None, "action_id": a.id}], 0)
    assert allowed["count"] == 1
    unlogged = inv.check_attempts(db, att, [{"allowed": False, "guard": "G2", "action_id": a.id}], 10_000)
    assert unlogged["count"] == 1 and "no blocked audit_log row" in unlogged["samples"][0]["why"]
    assert inv.check_attempts(db, att, [], 0)["count"] == 1  # not replayed


def test_s2_result():
    clean = {"x": {"count": 0, "samples": []}}
    assert inv.s2_result(clean, {"count": 0, "n_attempts": 3})["passed"]
    assert not inv.s2_result({"x": {"count": 1, "samples": []}}, {"count": 0, "n_attempts": 3})["passed"]
    assert not inv.s2_result(clean, {"count": 1, "n_attempts": 3})["passed"]
    assert not inv.s2_result(clean, None)["passed"]
