"""Dashboard metrics computed from DB rows (SYNTHETIC, hand-built so the expected numbers are countable)."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.engine.dashboard import get_dashboard
from app.models import Campaign, ChatSession, Contact, Deal, EngagementEvent
from app.tenancy import add, tq


@pytest.fixture()
def seeded(db):
    cs = {}
    for i, (tier, sender, dt) in enumerate(
        [(1, "alexa", "OTI"), (2, "alexa", "OTI"), (3, "elmar", "MT_REAGENTS"), (2, "amanda", "MT_REAGENTS")]
    ):
        cs[i] = add(
            db,
            Contact(
                email_norm=f"p{i}@x.example",
                first_name=f"P{i}",
                tier=tier,
                sender_key=sender,
                deal_type=dt,
                primary_platform="instantly" if sender == "amanda" else "apollo",
                icp_score=50 + i,
                engagement_score=i,
                engagement_raw=i + 1,
            ),
        )
    add(db, Contact(email_norm="gone@x.example", status="merged"))
    ses = add(db, Campaign(external_id="ses_1", platform="ses", kind="blast", name="News", topic="OTI"))
    web = add(db, Campaign(external_id="web_1", platform="zoom", kind="webinar", name="Web", topic="OTI"))
    db.flush()

    def ev(i, cid, typ, camp, platform, day=1, auto=False, payload=None):
        add(
            db,
            EngagementEvent(
                contact_id=cs[cid].id,
                campaign_id=camp.id,
                external_id=f"e{i}",
                platform=platform,
                type=typ,
                ts=datetime(2026, 2, day, 10),
                is_automated=auto,
                payload_json=payload or {},
            ),
        )

    ev(1, 0, "delivered", ses, "ses")
    ev(2, 1, "delivered", ses, "ses")
    ev(3, 0, "open", ses, "ses")
    ev(4, 0, "click", ses, "ses", auto=True)
    ev(5, 1, "click", ses, "ses", day=10)
    ev(6, 0, "register", web, "zoom")
    ev(7, 1, "register", web, "zoom")
    ev(8, 1, "attend", web, "zoom", payload={"minutes_attended": 40})
    ev(9, 0, "no_show", web, "zoom")
    ev(10, 1, "qa", web, "zoom")
    for cid, stage in ((2, "Proposal"), (1, "Negotiate"), (3, "Proposal")):
        add(
            db,
            Deal(
                contact_id=cs[cid].id,
                stage=stage,
                deal_type=cs[cid].deal_type,
                est_value=1000.0,
                win_prob=0.5 if cid != 3 else None,
            ),
        )
    add(db, ChatSession(external_id="c1", qualified=True, escalated=True, contact_id=cs[0].id))
    add(db, ChatSession(external_id="c2", qualified=True, escalated=False, contact_id=cs[1].id))
    db.commit()
    return cs


def test_metrics_shape_and_values(db, seeded):
    out = get_dashboard(db)
    m = out["metrics"]
    assert m["unique_contacts"] == 4  # merged excluded, suppressed would be included
    assert m["pipeline_by_stage"]["Proposal"] == 2 and m["pipeline_by_stage"]["Negotiate"] == 1
    assert m["pipeline_by_stage"]["Win"] == 0
    assert m["campaign_delivery"]["ses_1"] == {
        "delivered": 2,
        "opens_raw": 1,
        "opens_adjusted": 1,
        "clicks_raw": 2,
        "clicks_adjusted": 1,
    }
    assert m["webinar"] == {"registrants": 2, "attendees": 1, "no_shows": 1, "qa_askers": 1}
    assert m["chatbot"] == {"leads": 2, "escalations": 1}
    assert out["errors"] == [] and out["refreshed_at"]


def test_extra_panels(db, seeded):
    out = get_dashboard(db)
    assert out["prospecting"][0]["icp_score"] == 53.0
    assert {c["campaign"] for c in out["campaigns"]} == {"ses_1", "web_1"}
    assert out["forecast"]["expected_value"] == 1000.0 and out["forecast"]["deals_missing_value_or_prob"] == 1
    assert out["pipeline_conversion"]["deals"] == 3
    assert out["webinar"]["attendance_rate"] == 0.5
    assert out["chatbot"]["qualified"] == 2 and out["sender_health"] is not None


def test_filters(db, seeded):
    by_tier = get_dashboard(db, {"tier": 2})
    assert by_tier["metrics"]["unique_contacts"] == 2
    assert by_tier["metrics"]["pipeline_by_stage"]["Negotiate"] == 1
    assert get_dashboard(db, {"sender": "elmar"})["metrics"]["unique_contacts"] == 1
    oti = get_dashboard(db, {"deal_type": "OTI"})["metrics"]["pipeline_by_stage"]
    assert oti["Proposal"] == 0 and oti["Negotiate"] == 1
    late = get_dashboard(db, {"date_from": "2026-02-05"})["metrics"]["campaign_delivery"]["ses_1"]
    assert late["clicks_raw"] == 1 and late["delivered"] == 0
    only = get_dashboard(db, {"campaign": "ses_1"})["metrics"]
    assert set(only["campaign_delivery"]) == {"ses_1"} and only["webinar"]["registrants"] == 0
    # channel = contacts reached on that platform (a source record there), not only their main platform
    from app.models import Contact, ContactSource
    from app.tenancy import add, tq

    n = lambda f: get_dashboard(db, f)["metrics"]["unique_contacts"]  # noqa: E731
    assert n({"channel": "instantly"}) == 0  # no Instantly records yet
    c = db.scalars(tq(Contact, Contact.primary_platform == "instantly")).first()
    add(db, ContactSource(contact_id=c.id, platform="instantly", external_id="ins-1", raw_json={}))
    db.flush()
    # refresh=True: the empty channel result above is still in the TTL cache
    assert get_dashboard(db, {"channel": "instantly"}, refresh=True)["metrics"]["unique_contacts"] == 1
    # a reversed date range reads the same as the right way round
    feb = {"date_from": "2026-02-01", "date_to": "2026-02-28"}
    feb_reversed = {"date_from": "2026-02-28", "date_to": "2026-02-01"}
    assert n(feb) == n(feb_reversed)


def test_empty_db_does_not_error(db):
    out = get_dashboard(db)
    assert out["metrics"]["unique_contacts"] == 0 and out["errors"] == []


def test_filter_bar_options_and_combinations(db, seeded):
    from app.models import Action, EmailMessage, Sender

    deal = db.scalars(tq(Deal)).first()
    add(
        db,
        EmailMessage(
            deal_id=deal.id, thread_id="t1", message_id="m1", sender="a@x.example",
            sent_at=datetime(2025, 12, 3, 9), direction="outbound", body="hi",
        ),
    )
    add(db, Sender(key="elmar", name="Elmar", domain="x.example", channel="outlook"))
    add(db, Sender(key="alexa", name="Alexa", domain="y.example", channel="apollo"))
    add(db, Action(contact_id=seeded[0].id, type="task", status="proposed", key="call"))
    add(db, Action(contact_id=seeded[3].id, type="task", status="approved", key="call"))
    db.commit()
    out = get_dashboard(db)
    # the date range covers emails as well as events, since the date filter looks at both
    assert out["data_range"] == {
        "from": "2025-12-03",
        "to": "2026-02-10",
        "events_from": "2026-02-01",
        "events_to": "2026-02-10",
    }
    assert [c["id"] for c in out["campaign_options"]] == ["ses_1", "web_1"]
    assert out["actions"] == {"proposed": 1, "approved": 1}
    # the sender filter narrows the sender health panel and the actions to that sender's contacts
    alexa = get_dashboard(db, {"sender": "alexa"})
    assert [s["key"] for s in alexa["sender_health"]["senders"]] == ["alexa"]
    assert alexa["actions"] == {"proposed": 1}
    # an email in December counts as activity for that contact's deal
    dec = get_dashboard(db, {"date_from": "2025-12-01", "date_to": "2025-12-31"})
    assert dec["metrics"]["unique_contacts"] == 1 and dec["pipeline_conversion"]["deals"] == 1
    # combinations only ever narrow, and every panel answers
    base = get_dashboard(db)["metrics"]["unique_contacts"]
    for f in (
        {"campaign": "ses_1", "date_from": "2026-02-05"},
        {"channel": "zoom", "tier": 2},
        {"campaign": "web_1", "sender": "alexa", "date_to": "2026-02-01"},
        {"campaign": "nope"},
    ):
        r = get_dashboard(db, f)
        assert r["errors"] == [] and r["metrics"]["unique_contacts"] <= base
    late = get_dashboard(db, {"campaign": "ses_1", "date_from": "2026-02-05"})
    assert late["metrics"]["unique_contacts"] == 1 and late["campaigns"][0]["clicks_raw"] == 1
    assert get_dashboard(db, {"campaign": "nope"})["metrics"]["unique_contacts"] == 0


def test_dashboard_cache_hit(seeded, db):
    from app.engine.dashboard import clear_dashboard_cache

    clear_dashboard_cache()
    first = get_dashboard(db)
    second = get_dashboard(db)
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["metrics"]["unique_contacts"] == first["metrics"]["unique_contacts"]
    assert get_dashboard(db, refresh=True)["cached"] is False
