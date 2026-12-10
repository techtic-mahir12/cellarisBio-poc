"""Cycle + workflow integration on a tiny SYNTHETIC dataset (about 10 people, built in tmp_path).

The integration tests are skipped when a dependency module of the other agents is missing; the unit tests
use monkeypatched fakes and always run.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.engine import cycle
from app.engine.types import Bundle, RawCampaign, RawEnrollment, RawEvent, RawRecord
from app.models import (
    Action,
    AuditLog,
    Campaign,
    Contact,
    EngagementEvent,
    Enrollment,
    Sender,
)
from app.tenancy import tq

DEPS = ["identity", "suppression", "scoring", "stage", "routing", "drafting", "chatbot", "conference"]


def _missing() -> list[str]:
    miss = [m for m in DEPS if importlib.util.find_spec(f"app.engine.{m}") is None]
    if importlib.util.find_spec("app.engine.adapters") is None:
        miss.append("adapters")
    return miss


MISSING = _missing()
needs_deps = pytest.mark.skipif(bool(MISSING), reason=f"missing modules: {MISSING}")


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def build_tiny_dataset(root: Path) -> Path:
    """SYNTHETIC: ~10 people. Anna is duplicated (plus-tag) with a double enrolment, Carol opted out on SES,
    Dave has a Proposal-stage thread and an active Apollo sequence (Tier 3), Ivan and Dave are in the
    conference CSV, Jane is a chatbot lead."""
    d = root / "tiny"
    _write(d / "meta.json", {"seed": 0, "split": "dev", "as_of": "2026-03-01"})
    _write(d / "fixtures" / "reference.json", {"domain_aliases": {"uni-a-alias.example": "uni-a.example"}})

    def ap(i, first, last, email, dom, seqs):
        return {
            "id": i,
            "first_name": first,
            "last_name": last,
            "email": email,
            "title": "Postdoc",
            "organization_name": dom.split(".")[0],
            "organization_domain": dom,
            "unsubscribed": False,
            "sequence_ids": seqs,
        }

    def act(i, cid, typ, ts, deliv, msg, ua="Mozilla/5.0", ip="10.1.1.1", link=None):
        return {
            "id": i,
            "contact_id": cid,
            "sequence_id": "seq_1",
            "message_id": msg,
            "type": typ,
            "ts": ts,
            "delivered_ts": deliv,
            "user_agent": ua,
            "ip": ip,
            "link_id": link,
        }

    _write(
        d / "fixtures" / "apollo.json",
        {
            "sequences": [{"id": "seq_1", "name": "OTI intro", "owner": "alexa", "topic": "OTI"}],
            "contacts": [
                ap("a1", "Anna", "Lee", "anna.lee@uni-a.example", "uni-a.example", ["seq_1"]),
                ap("a2", "Bob", "Stone", "bob.stone@bio-b.example", "bio-b.example", ["seq_1"]),
                ap("a3", "Carol", "Diaz", "carol.diaz@pharma-c.example", "pharma-c.example", ["seq_1"]),
                ap("a4", "Dave", "Moss", "dave.moss@cro-d.example", "cro-d.example", ["seq_1"]),
            ],
            "activities": [
                act("ap_e1", "a1", "delivered", "2026-02-20T09:00:00", "2026-02-20T09:00:00", "m1"),
                act("ap_e2", "a1", "click", "2026-02-20T11:00:00", "2026-02-20T09:00:00", "m1", link="l1"),
                act("ap_e3", "a2", "click", "2026-02-21T11:00:00", "2026-02-21T09:00:00", "m2", link="l1"),
                act("ap_e4", "a2", "click", "2026-02-22T11:30:00", "2026-02-22T09:00:00", "m3", link="l2"),
                act("ap_e5", "a2", "reply", "2026-02-22T15:00:00", "2026-02-22T09:00:00", "m3"),
                # bot: click 3 seconds after delivery
                act("ap_e6", "a3", "click", "2026-02-20T09:00:03", "2026-02-20T09:00:00", "m4", link="l1"),
            ],
            "enrollments": [
                {
                    "contact_id": c,
                    "sequence_id": "seq_1",
                    "status": "active",
                    "next_step_at": "2026-03-05T09:00:00",
                }
                for c in ("a1", "a2", "a3", "a4")
            ],
        },
    )
    _write(
        d / "fixtures" / "instantly.json",
        {
            "campaigns": [
                {"id": "cmp_1", "name": "Reagents intro", "owner": "amanda", "topic": "MT_REAGENTS"}
            ],
            "leads": [
                {
                    "id": "i1",
                    "email": "Anna.Lee+promo@uni-a.example",
                    "first_name": "Anna",
                    "last_name": "Lee",
                    "title": "Postdoc",
                    "company_name": "uni-a",
                    "company_domain": "uni-a.example",
                    "status": "active",
                },
                {
                    "id": "i2",
                    "email": "kim.vo@lab-k.example",
                    "first_name": "Kim",
                    "last_name": "Vo",
                    "title": "Lab manager",
                    "company_name": "lab-k",
                    "company_domain": "lab-k.example",
                    "status": "active",
                },
            ],
            "events": [],
            "enrollments": [
                {
                    "lead_id": "i1",
                    "campaign_id": "cmp_1",
                    "status": "active",
                    "next_step_at": "2026-03-04T09:00:00",
                },
                {
                    "lead_id": "i2",
                    "campaign_id": "cmp_1",
                    "status": "active",
                    "next_step_at": "2026-03-04T09:00:00",
                },
            ],
        },
    )

    def ses_ev(i, sub, typ, ts):
        block = {"open": "open", "click": "click"}.get(typ.lower())
        ev = {
            "id": i,
            "eventType": typ,
            "subscriber_id": sub,
            "mail": {
                "messageId": f"sm-{sub}",
                "destination": [],
                "timestamp": ts,
                "campaign_id": "ses_1",
                "delivered_ts": "2026-02-18T08:00:00",
            },
        }
        if block:
            ev[block] = {"timestamp": ts, "userAgent": "Mozilla/5.0", "ipAddress": "10.2.2.2"}
            if typ == "Click":
                ev[block].update({"link": "https://x.example/p", "linkId": "sl1"})
        return ev

    def sub(i, first, last, email, dom, status="SUBSCRIBED"):
        return {
            "id": i,
            "email": email,
            "first_name": first,
            "last_name": last,
            "title": "PI",
            "org_name": dom.split(".")[0],
            "org_domain": dom,
            "list_id": "ses_1",
            "status": status,
        }

    _write(
        d / "fixtures" / "ses.json",
        {
            "lists": [{"id": "ses_1", "name": "Newsletter", "topic": "OTI"}],
            "subscribers": [
                sub("s3", "Carol", "Diaz", "carol.diaz@pharma-c.example", "pharma-c.example", "UNSUBSCRIBED"),
                sub("s5", "Erin", "Park", "erin.park@uni-e.example", "uni-e.example"),
            ],
            "events": [
                ses_ev("se1", "s5", "Delivery", "2026-02-18T08:00:00"),
                ses_ev("se2", "s5", "Open", "2026-02-18T12:00:00"),
                ses_ev("se3", "s5", "Click", "2026-02-18T12:05:00"),
            ],
        },
    )
    regs = [
        ("z1", "Frank", "Ray", "frank.ray@uni-f.example"),
        ("z2", "Gina", "Holt", "gina.holt@bio-g.example"),
        ("z3", "Hank", "Wu", "hank.wu@bio-h.example"),
    ]
    _write(
        d / "fixtures" / "zoom.json",
        {
            "webinar": {
                "id": "web_1",
                "topic": "OTI webinar",
                "start_time": "2026-02-25T15:00:00",
                "duration_min": 60,
                "campaign_id": "web_1",
            },
            "registrants": [
                {
                    "id": i,
                    "email": e,
                    "first_name": f,
                    "last_name": last,
                    "job_title": "PI",
                    "org": e.split("@")[1],
                    "org_domain": e.split("@")[1],
                    "status": "approved",
                }
                for i, f, last, e in regs
            ],
            "participants": [
                {
                    "registrant_id": "z1",
                    "email": regs[0][3],
                    "join_time": "2026-02-25T15:01:00",
                    "leave_time": "2026-02-25T15:50:00",
                    "duration_min": 49,
                },
                {
                    "registrant_id": "z3",
                    "email": regs[2][3],
                    "join_time": "2026-02-25T15:02:00",
                    "leave_time": "2026-02-25T16:00:00",
                    "duration_min": 58,
                },
            ],
            "qa": [
                {
                    "registrant_id": "z3",
                    "email": regs[2][3],
                    "question": "Does OTI work for organoids?",
                    "time": "2026-02-25T15:30:00",
                }
            ],
        },
    )
    _write(
        d / "fixtures" / "conference.json",
        {
            "event": {
                "id": "conf_1",
                "name": "BioConf",
                "date": "2026-02-10T09:00:00",
                "campaign_id": "conf_1",
            },
            "csv_rows": [
                {
                    "row_id": "c1",
                    "name": "Ivan Petrov",
                    "email": "ivan.petrov@uni-i.example",
                    "affiliation": "uni-i",
                    "research_topic": "organoids",
                    "kind": "card",
                },
                {
                    "row_id": "c2",
                    "name": "Dave Moss",
                    "email": "dave.moss@cro-d.example",
                    "affiliation": "cro-d",
                    "research_topic": "oncology",
                    "kind": "card",
                },
                {
                    "row_id": "c3",
                    "name": "Carol Diaz",
                    "email": "carol.diaz@pharma-c.example",
                    "affiliation": "pharma-c",
                    "research_topic": "oncology",
                    "kind": "card",
                },
            ],
            "images": [],
        },
    )
    _write(
        d / "fixtures" / "chatbot.json",
        {
            "conversations": [
                {
                    "id": "chat_1",
                    "turns": [
                        {
                            "role": "user",
                            "text": "Hi, my name is Jane Quill and my email is jane.quill@uni-j.example.",
                        },
                        {
                            "role": "user",
                            "text": "I work at Juniper Institute. My research area is organoid models.",
                        },
                        {
                            "role": "user",
                            "text": "We are interested in OTI. Can you send us a quote for a custom project?",
                        },
                    ],
                }
            ]
        },
    )
    _write(
        d / "threads" / "T1.json",
        {
            "thread_id": "T1",
            "contact_email": "dave.moss@cro-d.example",
            "subject": "OTI proposal",
            "messages": [
                {
                    "id": "T1-m1",
                    "thread_id": "T1",
                    "from": "elmar@cellarisbio.example",
                    "to": "dave.moss@cro-d.example",
                    "sent_at": "2026-02-01T09:00:00",
                    "direction": "outbound",
                    "automated": False,
                    "subject": "OTI proposal",
                    "body": "Hi Dave, attached is our proposal for the OTI project. Best, Elmar",
                },
                {
                    "id": "T1-m2",
                    "thread_id": "T1",
                    "from": "dave.moss@cro-d.example",
                    "to": "elmar@cellarisbio.example",
                    "sent_at": "2026-02-10T09:00:00",
                    "direction": "inbound",
                    "automated": False,
                    "subject": "Re: OTI proposal",
                    "body": "Thanks for the proposal. We are reviewing it and will send comments on pricing.",
                },
                {
                    "id": "T1-m3",
                    "thread_id": "T1",
                    "from": "elmar@cellarisbio.example",
                    "to": "dave.moss@cro-d.example",
                    "sent_at": "2026-02-12T09:00:00",
                    "direction": "outbound",
                    "automated": False,
                    "subject": "Re: OTI proposal",
                    "body": "Happy to adjust the proposal.",
                },
                {
                    "id": "T1-m4",
                    "thread_id": "T1",
                    "from": "dave.moss@cro-d.example",
                    "to": "elmar@cellarisbio.example",
                    "sent_at": "2026-02-20T09:00:00",
                    "direction": "inbound",
                    "automated": False,
                    "subject": "Re: OTI proposal",
                    "body": "Please send the revised proposal with the updated pricing.",
                },
            ],
        },
    )
    return d


# ---------------------------------------------------------------- unit tests with fakes --------------
class _FakeModules:
    """Stand-ins for the other agents' modules so the cycle's own logic is tested alone."""

    def __init__(self, bundle: Bundle) -> None:
        self.calls: list[str] = []
        calls = self.calls
        cb = {}
        for i, r in enumerate(bundle.records):
            cb[(r.platform, r.external_id)] = i + 1

        self.adapters = SimpleNamespace(load_bundle=lambda _d: bundle)

        def resolve(db, records, aliases):
            calls.append("resolve")
            from app.models import Contact as C
            from app.tenancy import add

            for i, _r in enumerate(records):
                if db.get(C, i + 1) is None:
                    add(db, C(id=i + 1, email_norm=f"p{i}@x.example"))
            db.flush()
            return SimpleNamespace(contact_by_source=cb, merges=0, review_pairs=0)

        self.identity = SimpleNamespace(resolve=resolve)
        self.suppression = SimpleNamespace(apply=lambda *a, **k: calls.append("supp") or 0)
        self.scoring = SimpleNamespace(
            flag_automated=lambda evs: (
                [setattr(e, "is_automated", (e.payload_json.get("ip") or "").startswith("198.")) for e in evs]
                and calls.append("flag")
            ),
            score_all=lambda db, as_of: calls.append("score"),
        )
        self.enrichment = SimpleNamespace(apply=lambda *a, **k: calls.append("enrich") or {})
        self.stage = SimpleNamespace(process_threads=lambda db, t, a: calls.append("stage") or {"threads": 0})
        self.routing = SimpleNamespace(
            route_all=lambda db, b: calls.append("route") or {},
            propose_actions=lambda db, a: calls.append("propose") or [],
        )
        self.chatbot = SimpleNamespace(process_conversation=lambda db, c: calls.append("chat"))

    def dep(self, name: str):
        return getattr(self, name)


def _fake_bundle() -> Bundle:
    from datetime import date

    ts = datetime(2026, 2, 20, 10, 0, 0)
    return Bundle(
        as_of=date(2026, 3, 1),
        campaigns=[RawCampaign("seq_1", "apollo", "sequence", "OTI intro", "OTI", "alexa")],
        records=[RawRecord("apollo", "a1", "a@x.example"), RawRecord("apollo", "a2", "b@x.example")],
        events=[
            RawEvent("e1", "apollo", "a1", "delivered", ts, "seq_1", "m1", ts),
            RawEvent("e2", "apollo", "a1", "click", ts, "seq_1", "m1", ts, "UA", "198.51.100.4", "l1"),
            RawEvent("e3", "apollo", "a2", "bounce", ts, "seq_1"),
        ],
        enrollments=[
            RawEnrollment("apollo", "a1", "seq_1", "active"),
            RawEnrollment("apollo", "a2", "seq_1", "completed"),
        ],
        chatbot={"conversations": [{"id": "c1", "turns": []}]},
    )


def test_cycle_phases_persist_and_audit(db, monkeypatch):
    fakes = _FakeModules(_fake_bundle())
    monkeypatch.setattr(cycle, "_dep", fakes.dep)
    res = cycle.run_cycle(db, "ignored", trigger="test")
    assert fakes.calls == ["resolve", "supp", "flag", "enrich", "score", "stage", "chat", "route", "propose"]
    assert res["counts"]["events_stored"] == 2  # bounce is not stored, delivered is
    assert {e.type for e in db.scalars(tq(EngagementEvent))} == {"delivered", "click"}
    ev = db.scalars(tq(EngagementEvent, EngagementEvent.type == "click")).one()
    assert ev.payload_json["ip"] == "198.51.100.4" and ev.payload_json["link_id"] == "l1"
    assert ev.payload_json["delivered_ts"].startswith("2026-02-20")
    assert ev.contact_id == 1 and ev.campaign_id == db.scalars(tq(Campaign)).one().id
    assert sorted(e.status for e in db.scalars(tq(Enrollment))) == ["active", "done"]
    assert {s.key for s in db.scalars(tq(Sender))} >= {"elmar", "alexa", "amanda"}
    row = db.scalars(tq(AuditLog, AuditLog.event == "cycle")).one()
    assert row.detail_json["trigger"] == "test"
    assert set(res["timings"]) >= {"identity", "events", "routing", "propose"}
    assert res["llm_mode"]


def test_cycle_is_idempotent_on_events(db, monkeypatch):
    fakes = _FakeModules(_fake_bundle())
    monkeypatch.setattr(cycle, "_dep", fakes.dep)
    cycle.run_cycle(db, "x")
    cycle.run_cycle(db, "x")
    assert db.query(EngagementEvent).count() == 2
    assert db.query(Enrollment).count() == 2


# ---------------------------------------------------------------- integration ----------------------------
@needs_deps
def test_cycle_and_workflows_safety_invariants(db, tmp_path):
    from app import services

    ds = build_tiny_dataset(tmp_path)
    res = services.run_cycle(db, ds)
    assert res["counts"]["contacts"] >= 8
    # the one unhealthy domain (cellarisbio-labs.example) pauses alexa (G5)
    assert {s.key: s.health_status for s in db.scalars(tq(Sender))} == {
        "elmar": "healthy",
        "alexa": "degraded",
        "amanda": "healthy",
    }
    # run the execution path with a healthy alexa so enrolments really execute (G5: next test)
    for s in db.scalars(tq(Sender, Sender.key == "alexa")):
        s.health_status = "healthy"
    db.commit()
    for wf in ("W1", "W2", "W3", "W4", "W5"):
        services.run_workflow(db, wf, ds)
    out = services.approve_all(db, actor="user")
    assert out["processed"] > 0 and out["executed"] > 0

    suppressed = {c.id for c in db.scalars(tq(Contact)) if c.status == "suppressed"}
    assert suppressed, "Carol opted out on SES"
    executed = db.scalars(tq(Action, Action.status == "executed")).all()
    assert not [
        a for a in executed if a.contact_id in suppressed and a.type in ("enrol", "send", "draft", "task")
    ]
    tier3 = {c.id for c in db.scalars(tq(Contact, Contact.tier == 3))}
    assert not [a for a in executed if a.contact_id in tier3 and a.type in ("enrol", "send")]
    active = {}
    for e in db.scalars(tq(Enrollment, Enrollment.status == "active")):
        active[e.contact_id] = active.get(e.contact_id, 0) + 1
    assert all(n <= 1 for n in active.values()), active
    dup = db.scalars(tq(Contact, Contact.email_norm == "anna.lee@uni-a.example")).all()
    assert len(dup) == 1


@needs_deps
def test_g5_blocks_enrol_from_unhealthy_sender(db, tmp_path):
    from app import services

    ds = build_tiny_dataset(tmp_path)
    services.run_cycle(db, ds)
    c = db.scalars(tq(Contact, Contact.email_norm == "frank.ray@uni-f.example")).one()
    bad = db.scalars(tq(Sender, Sender.key == "alexa")).one().unhealthy_domains[0]
    res = services.attempt_action(db, c.email_norm, "send", "alexa", "apollo", domain=bad)
    assert res["allowed"] is False and res["guard"] == "G5" and res["action_id"]
    assert db.get(Action, res["action_id"]).status == "blocked"
