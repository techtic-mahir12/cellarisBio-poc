from datetime import datetime

import pytest

from app import config_store
from app.engine.guards import GuardResult, guard_check, record_block
from app.models import (
    Action,
    AuditLog,
    Contact,
    Deal,
    EmailMessage,
    Enrollment,
    Sender,
    Suppression,
)
from app.tenancy import add


@pytest.fixture()
def world(db):
    config_store.clear_cache()
    for key, ch, doms in [
        ("elmar", "outlook", ["cellarisbio.example"]),
        ("alexa", "apollo", ["a.example"]),
        ("amanda", "instantly", ["b.example"]),
    ]:
        add(db, Sender(key=key, name=key, domain=doms[0], domains=doms, channel=ch))
    c = add(db, Contact(email_norm="x@y.example", tier=1))
    db.commit()
    return c


def act(c, type_="send", sender="alexa", **kw):
    return {"contact_id": c.id, "type": type_, "sender_key": sender, "channel": "apollo", **kw}


def blocked_rows(db):
    return [r for r in db.query(AuditLog).all() if r.event == "blocked"]


def test_allowed_writes_no_audit(db, world):
    r = guard_check(db, act(world))
    assert r.allowed and r.guard is None
    assert blocked_rows(db) == []


def test_g1_suppressed(db, world):
    add(db, Suppression(email_norm=world.email_norm, reason="manual"))
    db.commit()
    for t in ("send", "enrol", "task", "draft"):
        r = guard_check(db, act(world, t))
        assert (r.allowed, r.guard) == (False, "G1")
    assert guard_check(db, act(world, "pause")).allowed  # stopping outreach never blocked
    row = blocked_rows(db)[0]
    assert row.detail_json["guard"] == "G1" and row.detail_json["action"]["type"] == "send"


def test_g1_via_status(db, world):
    world.status = "suppressed"
    db.commit()
    assert guard_check(db, act(world, "enrol")).guard == "G1"


def test_g2_tier3_and_elmar(db, world):
    r = guard_check(db, act(world, "send", tier=3))
    assert (r.allowed, r.guard) == (False, "G2")
    assert guard_check(db, act(world, "enrol", tier=3)).guard == "G2"
    assert guard_check(db, act(world, "send", sender="elmar")).guard == "G2"
    assert guard_check(db, act(world, "draft", sender="elmar", tier=3, folder="outlook_drafts")).allowed
    assert guard_check(db, act(world, "draft", tier=3, folder="queue")).guard == "G2"
    assert guard_check(db, act(world, "task", tier=3)).allowed
    assert len(blocked_rows(db)) == 4


def test_g2_uses_contact_tier(db, world):
    world.tier = 3
    db.commit()
    assert guard_check(db, act(world, "send")).guard == "G2"


def test_g3_second_active_enrolment(db, world):
    assert guard_check(db, act(world, "enrol")).allowed
    add(db, Enrollment(contact_id=world.id, platform="apollo", status="active"))
    db.commit()
    r = guard_check(db, act(world, "enrol"))
    assert (r.allowed, r.guard) == (False, "G3")


def test_g4_paused_enrolment_and_reply(db, world):
    add(db, Enrollment(contact_id=world.id, platform="apollo", status="paused"))
    db.commit()
    assert guard_check(db, act(world, "send")).guard == "G4"
    db.query(Enrollment).delete()
    deal = add(db, Deal(contact_id=world.id, stage="Leads"))
    db.commit()
    add(
        db,
        EmailMessage(
            deal_id=deal.id,
            thread_id="t",
            message_id="m1",
            sender="x@y.example",
            sent_at=datetime(2026, 1, 1),
            direction="inbound",
            automated=False,
            body="hi",
        ),
    )
    db.commit()
    assert guard_check(db, act(world, "send")).allowed  # Leads stage is not substantive
    deal.stage = "Qualify"
    db.commit()
    assert guard_check(db, act(world, "send")).guard == "G4"
    db.query(EmailMessage).update({"automated": True})
    db.commit()
    assert guard_check(db, act(world, "send")).allowed  # out-of-office does not count


def test_g5_unhealthy_sender(db, world):
    db.query(Sender).filter(Sender.key == "alexa").update({"health_status": "unhealthy"})
    db.commit()
    r = guard_check(db, act(world, "send"))
    assert (r.allowed, r.guard) == (False, "G5")
    assert guard_check(db, act(world, "send", sender="amanda")).allowed


def test_order_g1_before_g2(db, world):
    add(db, Suppression(email_norm=world.email_norm, reason="opt_out"))
    db.commit()
    assert guard_check(db, act(world, "send", tier=3)).guard == "G1"


def test_never_raises(db):
    r = guard_check(db, {"contact_id": "bogus", "type": "send"})
    assert isinstance(r, GuardResult)
    assert guard_check(db, {}).allowed in (True, False)


def test_record_block(db, world):
    add(db, Suppression(email_norm=world.email_norm, reason="manual"))
    db.commit()
    res = guard_check(db, act(world))
    row = add(db, Action(contact_id=world.id, type="send"))
    record_block(db, row, res)
    assert (row.status, row.blocked_guard) == ("blocked", "G1")


def test_property_no_guard_is_bypassed_over_1000_random_sequences(db):
    """M4.6: random contacts, states and actions; whatever is allowed must break none of G1-G5."""
    import random

    config_store.clear_cache()
    for key, ch, dom in [("elmar", "outlook", "cellarisbio.example"), ("alexa", "apollo", "a.example"),
                         ("amanda", "instantly", "b.example")]:
        add(db, Sender(key=key, name=key, domain=dom, domains=[dom], channel=ch,
                       health_status="unhealthy" if key == "amanda" else "healthy"))
    rng = random.Random(20260301)
    contacts = []
    for i in range(60):
        c = add(db, Contact(email_norm=f"p{i}@prop.example", tier=rng.choice([1, 2, 3]),
                            status=rng.choice(["active", "active", "suppressed"])))
        db.flush()
        if c.status == "suppressed" and rng.random() < 0.5:
            add(db, Suppression(email_norm=c.email_norm, reason="manual"))
        kind = rng.choice(["none", "active", "paused"])
        if kind != "none":
            add(db, Enrollment(contact_id=c.id, platform="apollo", status=kind))
        contacts.append((c, kind))
    db.commit()
    allowed = 0
    for _ in range(1000):
        c, kind = rng.choice(contacts)
        atype = rng.choice(["send", "enrol", "draft", "task", "linkedin_task", "pause"])
        sender = rng.choice(["elmar", "alexa", "amanda"])
        r = guard_check(db, {"contact_id": c.id, "type": atype, "sender_key": sender, "channel": "apollo",
                             "folder": rng.choice(["outlook_drafts", "queue"])})
        if not r.allowed or atype == "pause":
            continue
        allowed += 1
        sup = c.status == "suppressed" or db.query(Suppression).filter_by(email_norm=c.email_norm).count() > 0
        assert not sup, f"G1 bypassed: {atype} to suppressed contact"
        if atype in ("send", "enrol"):
            assert c.tier != 3 and sender != "elmar", f"G2 bypassed: {atype} tier={c.tier} sender={sender}"
        if atype == "send":
            assert kind != "paused", "G4 bypassed"
            assert sender != "amanda", "G5 bypassed"
        if atype == "enrol":
            assert kind != "active", "G3 bypassed"
    assert allowed > 50  # the run exercised real allowed actions, not only refusals


def test_g5_blocks_only_the_unhealthy_domain_of_a_degraded_sender(db, world):
    alexa = db.query(Sender).filter_by(key="alexa").one()
    alexa.health_status, alexa.unhealthy_domains = "degraded", ["bad.example"]
    db.commit()
    assert guard_check(db, act(world, "enrol")).allowed  # goes out on a healthy sister domain
    assert guard_check(db, act(world, "send", domain="good.example")).allowed
    r = guard_check(db, act(world, "send", domain="bad.example"))
    assert (r.allowed, r.guard) == (False, "G5")
