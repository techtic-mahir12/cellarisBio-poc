"""M3 scoring: bots B1-B4 + human control, engagement raw vs adjusted, ICP ranking. SYNTHETIC fixtures."""

from datetime import date, datetime, timedelta

from app.engine.scoring import flag_automated, score_all
from app.models import Contact, EngagementEvent, Organization
from app.tenancy import add, tq

T0 = datetime(2026, 2, 1, 10, 0, 0)


def ev(contact_id, typ, ts, **p):
    return EngagementEvent(
        contact_id=contact_id,
        external_id=f"e{id(p)}{ts.timestamp()}{typ}{contact_id}",
        platform="apollo",
        type=typ,
        ts=ts,
        payload_json=p,
    )


def test_b1_click_within_10s_of_delivery():
    e = ev(1, "click", T0 + timedelta(seconds=4), delivered_ts=T0.isoformat(), message_id="m1", link_id="l1")
    flag_automated([e])
    assert e.is_automated and e.automated_rule == "B1"


def test_b2_all_links_same_minute():
    evs = [
        ev(
            1,
            "click",
            T0 + timedelta(minutes=30, seconds=s),
            delivered_ts=T0.isoformat(),
            message_id="m1",
            link_id=f"l{s}",
        )
        for s in (0, 5, 9)
    ]
    flag_automated(evs)
    assert all(e.is_automated and e.automated_rule == "B2" for e in evs)


def test_b3_scanner_user_agent_and_ip():
    ua = ev(
        1,
        "click",
        T0 + timedelta(hours=2),
        delivered_ts=T0.isoformat(),
        user_agent="Mozilla/5.0 ProofpointURLDefense/3.0",
        ip="8.8.8.8",
        message_id="m1",
        link_id="l1",
    )
    ip = ev(
        2,
        "open",
        T0 + timedelta(hours=2),
        delivered_ts=T0.isoformat(),
        user_agent="Mozilla",
        ip="203.0.113.7",
        message_id="m1",
    )
    flag_automated([ua, ip])
    assert ua.automated_rule == "B3" and ip.automated_rule == "B3"


def test_b4_same_second_org_opens_no_later_activity():
    opens = [
        ev(i, "open", T0 + timedelta(hours=3), message_id="m9", org_domain="big.example") for i in (1, 2, 3)
    ]
    keep = ev(4, "open", T0 + timedelta(hours=3, seconds=2), message_id="m9", org_domain="big.example")
    flag_automated(opens + [keep])
    assert all(o.automated_rule == "B4" for o in opens) and not keep.is_automated


def test_b4_not_when_later_real_activity():
    opens = [
        ev(i, "open", T0 + timedelta(hours=3), message_id="m9", org_domain="big.example") for i in (1, 2, 3)
    ]
    reply = ev(1, "reply", T0 + timedelta(hours=5))
    flag_automated(opens + [reply])
    assert not opens[0].is_automated and opens[1].automated_rule == "B4"


def test_human_control_not_flagged():
    e = ev(
        1,
        "click",
        T0 + timedelta(minutes=47),
        delivered_ts=T0.isoformat(),
        user_agent="Mozilla/5.0 Safari",
        ip="81.2.69.142",
        message_id="m1",
        link_id="l1",
    )
    o = ev(
        1, "open", T0 + timedelta(minutes=40), message_id="m1", org_domain="bio.example", user_agent="Mozilla"
    )
    flag_automated([e, o])
    assert not e.is_automated and not o.is_automated and e.automated_rule is None


def test_flag_is_rerunnable():
    e = ev(1, "click", T0 + timedelta(seconds=2), delivered_ts=T0.isoformat())
    flag_automated([e])
    e.payload_json = {**e.payload_json, "delivered_ts": (T0 - timedelta(hours=1)).isoformat()}
    flag_automated([e])
    assert not e.is_automated


def mk(db, email, title, focus, org_name, dom, seniority):
    org = add(db, Organization(name=org_name, domain=dom))
    db.flush()
    c = add(
        db,
        Contact(
            email_norm=email,
            first_name=email.split("@")[0],
            title=title,
            research_focus=focus,
            seniority=seniority,
            org_id=org.id,
        ),
    )
    db.flush()
    return c


def test_engagement_raw_vs_adjusted_and_decay(db):
    as_of = date(2026, 3, 1)
    c = mk(db, "a@x.example", "Scientist", None, "X Bio", "x.example", "scientist")
    now = datetime(2026, 3, 1, 12, 0)
    for e in (
        ev(c.id, "reply", now),
        ev(c.id, "click", now - timedelta(days=45)),
        ev(
            c.id,
            "click",
            now,
        ),
        ev(c.id, "attend", now, minutes_attended=60),
    ):
        add(db, e)
    bot = ev(c.id, "click", now, message_id="mb")
    bot.is_automated, bot.automated_rule = True, "B3"
    add(db, bot)
    db.flush()
    score_all(db, as_of)
    # adjusted: reply 10 + click 4 + attend (8 + 6) + click 4 * 0.5 (one half-life ago) = 30
    # raw adds the bot click
    assert abs(c.engagement_score - 30.0) < 0.01
    assert abs(c.engagement_raw - 34.0) < 0.01


def test_icp_ranking_hand_ordered(db):
    best = mk(
        db,
        "1@a.example",
        "Director of Organoid Research",
        "organoid 3d culture",
        "Pharma Therapeutics",
        "p.example",
        "director",
    )
    good = mk(
        db, "2@a.example", "Senior Scientist", "oncology tumor models", "Cell Biotech", "b.example", "senior"
    )
    mid = mk(
        db, "3@a.example", "Research Associate", "neuroscience", "State University", "u.edu", "researcher"
    )
    low = mk(db, "4@a.example", "Procurement Manager", None, "Office Supplies Ltd", "o.example", "manager")
    score_all(db, date(2026, 3, 1))
    scores = [c.icp_score for c in (best, good, mid, low)]
    assert scores == sorted(scores, reverse=True) and len(set(scores)) == 4
    assert all(0 <= s <= 100 for s in scores)
    assert db.scalars(tq(Contact, Contact.id == best.id)).one().target_class == "cell_models"
