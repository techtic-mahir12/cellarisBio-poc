import json
from datetime import date, datetime

import pytest

from app import config_store
from app.engine.adapters import get_adapter, load_bundle
from app.models import AuditLog, Contact, Enrollment, Sender, Suppression
from app.tenancy import add


def w(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


@pytest.fixture()
def ds(tmp_path):
    d = tmp_path / "ds"
    f = d / "fixtures"
    w(d / "meta.json", {"seed": 1, "split": "dev", "as_of": "2026-03-01"})
    w(f / "reference.json", {"domain_aliases": {"old.example": "new.example"}})
    w(
        f / "apollo.json",
        {
            "sequences": [{"id": "ap_s1", "name": "S1", "owner": "alexa", "topic": "OTI"}],
            "contacts": [
                {
                    "id": "ap_1",
                    "first_name": "A",
                    "last_name": "B",
                    "email": "a@x.example",
                    "title": "PI",
                    "organization_name": "X",
                    "organization_domain": "x.example",
                    "unsubscribed": True,
                    "sequence_ids": ["ap_s1"],
                }
            ],
            "activities": [
                {
                    "id": "ev1",
                    "contact_id": "ap_1",
                    "sequence_id": "ap_s1",
                    "message_id": "m1",
                    "type": "click",
                    "ts": "2026-02-01T10:00:05",
                    "delivered_ts": "2026-02-01T10:00:00",
                    "user_agent": "UA",
                    "ip": "1.2.3.4",
                    "link_id": "l1",
                }
            ],
            "enrollments": [
                {
                    "contact_id": "ap_1",
                    "sequence_id": "ap_s1",
                    "status": "active",
                    "next_step_at": "2026-03-05T09:00:00",
                }
            ],
        },
    )
    w(
        f / "instantly.json",
        {
            "campaigns": [{"id": "in_c1", "name": "C", "owner": "amanda", "topic": "MT_REAGENTS"}],
            "leads": [
                {
                    "id": "in_1",
                    "email": "b@x.example",
                    "first_name": "B",
                    "last_name": "C",
                    "title": "Dr",
                    "company_name": "Y",
                    "company_domain": "y.example",
                    "status": "unsubscribed",
                },
                {
                    "id": "in_2",
                    "email": "c@x.example",
                    "first_name": "C",
                    "last_name": "D",
                    "title": "Dr",
                    "company_name": "Y",
                    "company_domain": "y.example",
                    "status": "active",
                },
            ],
            "events": [
                {
                    "id": f"ie{i}",
                    "lead_id": "in_2",
                    "campaign_id": "in_c1",
                    "message_id": "m",
                    "event_type": t,
                    "timestamp": "2026-02-02T10:00:00",
                    "delivered_at": "2026-02-02T09:00:00",
                    "user_agent": None,
                    "ip_address": "5.5.5.5",
                    "link_id": None,
                }
                for i, t in enumerate(["email_sent", "email_opened", "link_clicked", "reply_received"])
            ],
            "enrollments": [
                {"lead_id": "in_2", "campaign_id": "in_c1", "status": "paused", "next_step_at": None}
            ],
        },
    )
    w(
        f / "ses.json",
        {
            "lists": [{"id": "ses_1", "name": "News", "topic": "OTI"}],
            "subscribers": [
                {
                    "id": "s1",
                    "email": "s@z.example",
                    "first_name": "S",
                    "last_name": "T",
                    "title": "T",
                    "org_name": "Z",
                    "org_domain": "z.example",
                    "list_id": "ses_1",
                    "status": "UNSUBSCRIBED",
                }
            ],
            "events": [
                {
                    "id": "se1",
                    "eventType": "Delivery",
                    "subscriber_id": "s1",
                    "mail": {"messageId": "mm", "campaign_id": "ses_1", "timestamp": "2026-02-03T08:00:00"},
                },
                {
                    "id": "se2",
                    "eventType": "Open",
                    "subscriber_id": "s1",
                    "mail": {"messageId": "mm", "campaign_id": "ses_1", "timestamp": "2026-02-03T08:00:00"},
                    "open": {"timestamp": "2026-02-03T08:30:00", "userAgent": "ua", "ipAddress": "9.9.9.9"},
                },
                {
                    "id": "se3",
                    "eventType": "Click",
                    "subscriber_id": "s1",
                    "mail": {
                        "messageId": "mm",
                        "campaign_id": "ses_1",
                        "timestamp": "2026-02-03T08:00:00",
                        "delivered_ts": "2026-02-03T08:00:00",
                    },
                    "click": {"timestamp": "2026-02-03T08:31:00", "link": "http://l", "linkId": "L1"},
                },
                {
                    "id": "se4",
                    "eventType": "Bounce",
                    "subscriber_id": "s1",
                    "mail": {"messageId": "mm", "campaign_id": "ses_1", "timestamp": "2026-02-03T08:00:00"},
                    "bounce": {"bounceType": "Permanent", "timestamp": "2026-02-03T08:01:00"},
                },
                {
                    "id": "se5",
                    "eventType": "Complaint",
                    "subscriber_id": "s1",
                    "mail": {"messageId": "mm", "campaign_id": "ses_1", "timestamp": "2026-02-03T08:00:00"},
                    "complaint": {"timestamp": "2026-02-03T09:00:00"},
                },
            ],
        },
    )
    w(
        f / "zoom.json",
        {
            "webinar": {
                "id": "wb1",
                "topic": "T",
                "start_time": "2026-02-10T15:00:00",
                "duration_min": 60,
                "campaign_id": "zoom_1",
            },
            "registrants": [
                {
                    "id": "r1",
                    "email": "r1@q.example",
                    "first_name": "R",
                    "last_name": "One",
                    "job_title": "PI",
                    "org": "Q",
                    "org_domain": "q.example",
                    "status": "approved",
                },
                {
                    "id": "r2",
                    "email": "r2@q.example",
                    "first_name": "R",
                    "last_name": "Two",
                    "job_title": "PI",
                    "org": "Q",
                    "org_domain": "q.example",
                    "status": "approved",
                },
            ],
            "participants": [
                {
                    "registrant_id": "r1",
                    "email": "r1@q.example",
                    "join_time": "2026-02-10T15:01:00",
                    "leave_time": "2026-02-10T15:40:00",
                    "duration_min": 39,
                }
            ],
            "qa": [
                {
                    "registrant_id": "r1",
                    "email": "r1@q.example",
                    "question": "why?",
                    "time": "2026-02-10T15:30:00",
                }
            ],
        },
    )
    w(
        f / "conference.json",
        {
            "event": {"id": "conf_1", "name": "Conf", "date": "2026-02-20", "campaign_id": "conf_1"},
            "csv_rows": [
                {
                    "row_id": "c1",
                    "name": "Ann Lee",
                    "email": "ann@u.example",
                    "affiliation": "U",
                    "research_topic": "organoids",
                    "kind": "card",
                }
            ],
            "images": [],
        },
    )
    w(f / "chatbot.json", {"conversations": [{"id": "ch1", "turns": [{"role": "user", "text": "hi"}]}]})
    w(
        d / "threads" / "T1.json",
        {
            "thread_id": "T1",
            "contact_email": "a@x.example",
            "subject": "Quote",
            "messages": [
                {
                    "id": "T1-m1",
                    "thread_id": "T1",
                    "from": "a@x.example",
                    "to": "e@cellarisbio.example",
                    "sent_at": "2026-02-05T10:00:00",
                    "direction": "inbound",
                    "automated": True,
                    "subject": "Re",
                    "body": "OOO",
                }
            ],
        },
    )
    return d


def test_load_bundle_mapping(ds):
    b = load_bundle(ds)
    assert b.as_of == date(2026, 3, 1)
    assert b.domain_aliases == {"old.example": "new.example"}
    recs = {(r.platform, r.external_id): r for r in b.records}
    assert recs[("apollo", "ap_1")].unsubscribed and recs[("apollo", "ap_1")].org_name == "X"
    assert recs[("instantly", "in_1")].unsubscribed and not recs[("instantly", "in_2")].unsubscribed
    assert recs[("ses", "s1")].unsubscribed and recs[("ses", "s1")].org_domain == "z.example"
    assert recs[("zoom", "r1")].title == "PI"
    c = recs[("conference", "c1")]
    assert (c.first_name, c.last_name, c.org_name) == ("Ann", "Lee", "U")

    ev = {e.external_id: e for e in b.events}
    assert [ev[f"ie{i}"].type for i in range(4)] == ["delivered", "open", "click", "reply"]
    assert ev["ev1"].type == "click" and ev["ev1"].delivered_ts == datetime(2026, 2, 1, 10, 0, 0)
    assert ev["ev1"].campaign_external_id == "ap_s1" and ev["ev1"].link_id == "l1"
    assert [ev[f"se{i}"].type for i in range(1, 6)] == ["delivered", "open", "click", "bounce", "complaint"]
    assert ev["se2"].ts == datetime(2026, 2, 3, 8, 30) and ev["se2"].user_agent == "ua"
    assert ev["se3"].link_id == "L1" and ev["se3"].delivered_ts == datetime(2026, 2, 3, 8, 0)
    assert ev["se4"].payload["bounceType"] == "Permanent" and ev["se4"].org_domain == "z.example"
    assert ev["r1:register"].type == "register" and ev["r2:register"].campaign_external_id == "zoom_1"
    assert ev["r1:attend"].payload["minutes_attended"] == 39
    assert ev["r2:no_show"].type == "no_show" and "r1:no_show" not in ev
    assert ev["r1:qa:0"].payload["question"] == "why?"
    assert ev["c1:attend"].campaign_external_id == "conf_1" and ev["c1:attend"].platform == "conference"

    enr = {(e.platform, e.record_external_id): e for e in b.enrollments}
    assert enr[("apollo", "ap_1")].status == "active" and enr[("apollo", "ap_1")].next_step_at
    assert enr[("instantly", "in_2")].status == "paused"
    kinds = {c.external_id: c.kind for c in b.campaigns}
    assert kinds["ap_s1"] == "sequence" and kinds["ses_1"] == "blast" and kinds["zoom_1"] == "webinar"
    assert kinds["conf_1"] == "conference"
    assert b.webinar["id"] == "wb1" and b.conference["event"]["id"] == "conf_1"
    assert b.chatbot["conversations"][0]["id"] == "ch1"
    t = b.threads[0]
    assert t.thread_id == "T1" and t.messages[0].automated and t.messages[0].sender == "a@x.example"
    assert t.messages[0].sent_at == datetime(2026, 2, 5, 10)


def test_load_bundle_missing_files(tmp_path):
    b = load_bundle(tmp_path)
    assert b.records == [] and b.events == [] and b.threads == [] and b.chatbot is None
    assert b.webinar is None and b.domain_aliases == {}


@pytest.fixture()
def world(db, tmp_path, monkeypatch):
    config_store.clear_cache()
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path / "out"))
    for key, ch in [("elmar", "outlook"), ("alexa", "apollo")]:
        add(db, Sender(key=key, name=key, domain="d.example", domains=["d.example"], channel=ch))
    c = add(db, Contact(email_norm="k@x.example", tier=2))
    db.commit()
    return c, tmp_path / "out"


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_outbound_allowed_writes_outbox(db, world):
    c, out = world
    a = get_adapter("apollo", db=db)
    r = a.enrol(c.id, "OTI|T2|Leads|alexa|apollo|intro")
    assert r["ok"] and not r.get("blocked")
    got = lines(out / "apollo.jsonl")
    assert len(got) == 1 and got[0]["payload"]["bucket_key"].startswith("OTI") and got[0]["timestamp"]
    d = get_adapter("outlook", db=db).create_draft({"contact_id": c.id}, "s", "b", tier=2)
    assert d["ok"] and lines(out / "outlook.jsonl")[0]["payload"]["folder"] == "outlook_drafts"
    assert get_adapter("linkedin", db=db).create_task(c.id, "linkedin")["ok"]
    assert lines(out / "linkedin.jsonl")[0]["method"] == "linkedin_task"


def test_blocked_call_writes_nothing(db, world):
    c, out = world
    add(db, Suppression(email_norm=c.email_norm, reason="opt_out"))
    db.commit()
    a = get_adapter("apollo", db=db)
    for r in (a.enrol(c.id, "k"), a.send(c.id, "s", "b"), a.create_task(c.id, "follow_up")):
        assert r["ok"] is False and r["blocked"] is True and r["guard"] == "G1" and r["reason"]
    assert not (out / "apollo.jsonl").exists()
    assert db.query(AuditLog).filter(AuditLog.event == "blocked").count() == 3


def test_pause_always_allowed_and_tier3_send_blocked(db, world):
    c, out = world
    add(db, Suppression(email_norm=c.email_norm, reason="opt_out"))
    c.tier = 3
    add(db, Enrollment(contact_id=c.id, platform="apollo", status="active"))
    db.commit()
    a = get_adapter("apollo", db=db)
    assert a.pause_enrolment(c.id, reason="suppressed")["ok"]
    assert lines(out / "apollo.jsonl")[0]["method"] == "pause"
    c.status = "active"
    db.query(Suppression).delete()
    db.commit()
    assert a.send(c.id, "s", "b")["guard"] == "G2"


def test_needs_db_and_unknown_platform(world):
    with pytest.raises(ValueError):
        get_adapter("apollo").enrol(1, "k")
    with pytest.raises(ValueError):
        get_adapter("nope")
