"""Dashboard metrics computed from DB rows (SYNTHETIC, hand-built so the expected numbers are countable)."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.engine.dashboard import get_dashboard
from app.models import Campaign, ChatSession, Contact, Deal, EngagementEvent
from app.tenancy import add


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
    ch = get_dashboard(db, {"channel": "instantly"})["metrics"]
    assert ch["unique_contacts"] == 1


def test_empty_db_does_not_error(db):
    out = get_dashboard(db)
    assert out["metrics"]["unique_contacts"] == 0 and out["errors"] == []
