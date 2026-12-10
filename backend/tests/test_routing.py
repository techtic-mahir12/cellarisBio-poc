"""M4 routing: tier rules, tags, K1, platform / sender, bucket key, and propose_actions starting state.
Guards and the adapter are replaced by fakes (their own tests live with their owner). SYNTHETIC fixtures."""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.engine import routing as rt
from app.engine.types import Bundle
from app.models import (
    Action,
    Campaign,
    ChatSession,
    Contact,
    ContactSource,
    Deal,
    EmailMessage,
    EmailThread,
    EngagementEvent,
    Enrollment,
    SequenceBucket,
)
from app.tenancy import add, tq

AS_OF = date(2026, 3, 1)
NOW = datetime(2026, 2, 20, 10, 0)
_n = {"i": 0}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    paused = []
    monkeypatch.setattr(
        rt, "_pause_on_platform", lambda db, c, e, reason="": (paused.append(e.id), {"adapter": "fake"})[1]
    )

    def guard(db, action):
        if action["type"] == "enrol":  # G3 stand-in: a second active enrolment blocks
            n = len(
                list(
                    db.scalars(
                        tq(
                            Enrollment,
                            Enrollment.contact_id == action["contact_id"],
                            Enrollment.status == "active",
                        )
                    )
                )
            )
            if n >= 1:
                return SimpleNamespace(allowed=False, guard="G3", reason="active enrolment exists")
        return SimpleNamespace(allowed=True, guard=None, reason="")

    monkeypatch.setattr(rt, "_guard_check", guard)
    return paused


def person(db, email, platforms=("apollo",), **kw):
    c = add(db, Contact(email_norm=email, first_name=email.split("@")[0], **kw))
    db.flush()
    for p in platforms:
        _n["i"] += 1
        add(
            db,
            ContactSource(contact_id=c.id, platform=p, external_id=f"x{_n['i']}", raw_json={"email": email}),
        )
    db.flush()
    return c


def event(db, c, typ, platform="apollo", campaign=None, auto=False, **payload):
    _n["i"] += 1
    add(
        db,
        EngagementEvent(
            contact_id=c.id,
            campaign_id=campaign.id if campaign else None,
            external_id=f"e{_n['i']}",
            platform=platform,
            type=typ,
            ts=NOW,
            is_automated=auto,
            payload_json=payload,
        ),
    )
    db.flush()


def campaign(db, kind, topic, platform="apollo"):
    _n["i"] += 1
    k = add(db, Campaign(external_id=f"c{_n['i']}", platform=platform, kind=kind, name=topic, topic=topic))
    db.flush()
    return k


def deal(db, c, stage, thread_text="", tid=None):
    _n["i"] += 1
    tid = tid or f"T{_n['i']}"
    d = add(db, Deal(contact_id=c.id, thread_ref=tid, stage=stage))
    db.flush()
    add(db, EmailThread(deal_id=d.id, thread_id=tid, subject="Hello"))
    add(
        db,
        EmailMessage(
            deal_id=d.id,
            thread_id=tid,
            message_id=f"{tid}-1",
            sender="a",
            sent_at=NOW,
            direction="inbound",
            body=thread_text,
        ),
    )
    db.flush()
    return d


def route(db, bundle=None):
    return rt.route_all(db, bundle or Bundle(as_of=AS_OF))


@pytest.mark.parametrize("stage", ["Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Old clients"])
def test_t3_stages(db, stage):
    c = person(db, "a@x.example")
    deal(db, c, stage)
    route(db)
    assert (c.tier, c.sender_key, c.primary_platform) == (3, "elmar", "outlook")
    assert c.bucket_key == f"OTI|T3|{stage}|elmar|outlook|supervised"
    assert db.scalars(tq(SequenceBucket)).one().cadence_days is None


def test_t3_beats_t2_signals(db):
    c = person(db, "a@x.example")
    event(db, c, "reply")
    deal(db, c, "Negotiate")
    route(db)
    assert c.tier == 3 and c.bucket_key.endswith("|supervised")


def test_tier2_and_tag_precedence(db):
    reply = person(db, "reply@x.example")
    event(db, reply, "reply")
    web = person(db, "web@x.example", platforms=("zoom",))
    event(db, web, "attend", platform="zoom", minutes_attended=40)
    conf = person(db, "conf@x.example")
    event(db, conf, "attend", platform="conference")
    event(db, conf, "attend", platform="zoom")
    event(db, conf, "reply")
    chat = person(db, "chat@x.example")
    db.add(ChatSession(contact_id=chat.id, qualified=True))
    both = person(db, "both@x.example")
    event(db, both, "attend", platform="zoom")
    event(db, both, "reply")
    person(db, "eng@x.example", engagement_score=9.0)
    sil = person(db, "sil@x.example")
    deal(db, sil, "Silent")
    lose = person(db, "lose@x.example")
    deal(db, lose, "Lose")
    noshow = person(db, "ns@x.example", platforms=("zoom",))
    event(db, noshow, "no_show", platform="zoom")
    person(db, "plain@x.example")
    leads = person(db, "leads@x.example")
    deal(db, leads, "Leads")
    botonly = person(db, "bot@x.example", engagement_raw=40.0)
    event(db, botonly, "reply", auto=True)
    db.flush()
    route(db)
    got = {c.email_norm.split("@")[0]: (c.tier, c.bucket_key.split("|")[-1]) for c in db.scalars(tq(Contact))}
    assert got == {
        "reply": (2, "reply_followup"),
        "web": (2, "webinar_attended"),
        "conf": (2, "conference"),
        "chat": (2, "chatbot_lead"),
        "both": (2, "webinar_attended"),
        "eng": (2, "engaged"),
        "sil": (2, "reactivation"),
        "lose": (2, "nurture"),
        "ns": (1, "webinar_noshow"),
        "plain": (1, "intro"),
        "leads": (1, "intro"),
        "bot": (1, "intro"),
    }
    stage_of = {c.email_norm.split("@")[0]: c.bucket_key.split("|")[2] for c in db.scalars(tq(Contact))}
    assert stage_of["sil"] == "Silent" and stage_of["plain"] == "Leads"


def test_cadence_in_buckets(db):
    person(db, "t1@x.example")
    c2 = person(db, "t2@x.example")
    event(db, c2, "reply")
    route(db)
    cad = {b.tier: b.cadence_days for b in db.scalars(tq(SequenceBucket))}
    assert cad == {1: 8, 2: 4}
    route(db)  # idempotent: no duplicate buckets
    assert len(list(db.scalars(tq(SequenceBucket)))) == 2


def test_platform_and_sender(db):
    both = person(db, "b@x.example", platforms=("instantly", "apollo"))
    inst = person(db, "i@x.example", platforms=("instantly", "ses"))
    other = person(db, "o@x.example", platforms=("ses",))
    route(db)
    assert (both.primary_platform, both.sender_key) == ("apollo", "alexa")
    assert (inst.primary_platform, inst.sender_key) == ("instantly", "amanda")
    assert (other.primary_platform, other.sender_key) == ("apollo", "alexa")


def test_k1_order(db):
    thread_c = person(db, "thread@x.example")
    deal(db, thread_c, "Leads", "We would like to buy your Reagents for the assay.")
    camp_oti = campaign(db, "sequence", "OTI")
    camp_rg = campaign(db, "blast", "MT_REAGENTS", "ses")
    camp_c = person(db, "camp@x.example")
    for k in (camp_rg, camp_rg, camp_oti):
        event(db, camp_c, "open", campaign=k)
    both = person(db, "both@x.example")  # thread beats campaign
    event(db, both, "click", campaign=camp_oti)
    deal(db, both, "Leads", "Interested in your Services.")
    web = person(db, "web@x.example", platforms=("zoom",))
    event(db, web, "attend", platform="zoom", campaign=campaign(db, "webinar", "OTI", "zoom"))
    chat = person(db, "chat@x.example", platforms=("chatbot",))
    none = person(db, "none@x.example")
    bundle = Bundle(
        as_of=AS_OF,
        chatbot={
            "conversations": [
                {
                    "id": "c1",
                    "turns": [
                        {
                            "role": "user",
                            "text": "Hi, I am Chat, chat@x.example. I am interested in MICRO-TAG reagents.",
                        }
                    ],
                }
            ]
        },
    )
    route(db, bundle)
    got = {c.email_norm.split("@")[0]: c.deal_type for c in db.scalars(tq(Contact))}
    assert got == {
        "thread": "MT_REAGENTS",
        "camp": "MT_REAGENTS",
        "both": "MT_SERVICES",
        "web": "OTI",
        "chat": "MT_REAGENTS",
        "none": "OTI",
    }
    assert chat.bucket_key.startswith("MT_REAGENTS|") and none.bucket_key.startswith("OTI|")
    assert db.scalars(tq(Deal, Deal.contact_id == both.id)).one().deal_type == "MT_SERVICES"


def test_chatbot_email_without_contact_is_ignored(db):
    c = person(db, "known@x.example")
    bundle = Bundle(
        as_of=AS_OF,
        chatbot={
            "conversations": [
                {
                    "id": "c1",
                    "turns": [{"role": "user", "text": "I am stranger@y.example and want services."}],
                }
            ]
        },
    )
    route(db, bundle)
    assert c.deal_type == "OTI" and len(list(db.scalars(tq(Contact)))) == 1


# ------------------------------------------------------------------ propose_actions


def enrol(db, c, platform="apollo", ref="seq", status="active"):
    e = add(db, Enrollment(contact_id=c.id, platform=platform, external_ref=ref, status=status))
    db.flush()
    return e


def by_type(actions):
    out = {}
    for a in actions:
        out.setdefault(a.type, []).append(a)
    return out


def test_baseline_enrol_for_eligible_only(db):
    t1 = person(db, "t1@x.example")
    t2 = person(db, "t2@x.example")
    event(db, t2, "reply")
    sup = person(db, "sup@x.example", status="suppressed")
    t3 = person(db, "t3@x.example")
    deal(db, t3, "Proposal")
    route(db)
    acts = rt.propose_actions(db, AS_OF)
    enrols = {a.contact_id: a for a in acts if a.type == "enrol"}
    assert set(enrols) == {t1.id, t2.id}
    assert enrols[t1.id].status == "proposed" and enrols[t1.id].key == t1.bucket_key
    assert enrols[t2.id].workflow == "cycle" and enrols[t2.id].tier == 2
    ev = enrols[t2.id].evidence_json[0]
    assert ev["signals"]["real_reply"] and ev["bucket_key"] == t2.bucket_key
    assert sup.id not in enrols
    again = rt.propose_actions(db, AS_OF)  # idempotent
    assert not [a for a in again if a.type == "enrol"]


def test_suppressed_contact_is_stopped(db, fakes):
    sup = person(db, "sup@x.example", status="suppressed")
    e = enrol(db, sup)
    route(db)
    acts = rt.propose_actions(db, AS_OF)
    assert [a.type for a in acts] == ["pause"] and e.status == "paused" and e.paused_reason == "suppressed"
    assert acts[0].status == "executed" and acts[0].decided_by == "system" and fakes == [e.id]


def test_tier3_active_enrolment_paused_and_elmar_draft(db):
    c = person(db, "t3@x.example")
    e = enrol(db, c)
    deal(db, c, "Old clients")
    route(db)
    acts = by_type(rt.propose_actions(db, AS_OF))
    assert e.status == "paused" and "Tier 3" in e.paused_reason
    draft = acts["draft"][0]
    assert draft.key == "elmar" and draft.reason == "Tier 3: supervised only" and draft.status == "proposed"
    assert draft.payload_json["folder"] == "outlook_drafts" and "enrol" not in acts


def test_several_active_keep_first_pause_rest(db):
    c = person(db, "multi@x.example", platforms=("apollo", "instantly"))
    first = enrol(db, c, "apollo", "s1")
    second = enrol(db, c, "instantly", "s2")
    third = enrol(db, c, "apollo", "s3")
    route(db)
    acts = by_type(rt.propose_actions(db, AS_OF))
    assert first.status == "active" and second.status == third.status == "paused"
    assert len(acts["pause"]) == 2
    enrol_action = acts["enrol"][
        0
    ]  # the guard (G3 stand-in) sees the kept enrolment and blocks the duplicate
    assert enrol_action.status == "blocked" and enrol_action.blocked_guard == "G3"


def test_c2_substantive_reply_pauses_all(db):
    c = person(db, "c2@x.example")
    e = enrol(db, c)
    event(db, c, "reply")
    deal(db, c, "Negotiate")
    route(db)
    acts = by_type(rt.propose_actions(db, AS_OF))
    assert e.status == "paused" and e.paused_reason.startswith("C2")
    assert acts["pause"][0].evidence_json[0]["rule"] == "C2"


def test_tier2_review_flag_off_approves(db, monkeypatch):
    c = person(db, "t2@x.example")
    event(db, c, "reply")
    route(db)
    real = rt.load_config
    monkeypatch.setattr(
        rt, "load_config", lambda n: {**real(n), "tier2_review": False} if n == "tiers" else real(n)
    )
    act = rt.propose_actions(db, AS_OF)[0]
    assert act.status == "approved" and db.scalars(tq(Action)).first().type == "enrol"
