"""M4 routing: tier T1-T3, tag, deal type K1, platform / sender, bucket key, SequenceBucket, and the baseline
`propose_actions` that also resolves the starting state coming from the platforms (contracts section 3).

The guard check and the adapter are reached through `_guard_check` / `_pause_on_platform` (lazy imports): the
module works before those modules exist and tests can replace them.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.clock import utcnow
from app.engine.identity import load_config, normalise_email
from app.engine.stage import clean_body
from app.engine.types import Bundle
from app.models import (
    Action,
    AuditLog,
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
    TenantConfig,
)
from app.tenancy import add, tq

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


@dataclass
class RoutingReport:
    contacts: int = 0
    by_tier: dict[int, int] = field(default_factory=dict)
    by_tag: dict[str, int] = field(default_factory=dict)
    by_deal_type: dict[str, int] = field(default_factory=dict)
    k1_source: dict[str, int] = field(default_factory=dict)
    buckets: int = 0
    changed: int = 0


@dataclass
class Signals:
    real_reply: bool = False
    webinar_attended: bool = False
    conference_met: bool = False
    chatbot_lead: bool = False
    webinar_noshow: bool = False
    engaged: bool = False
    deal: Deal | None = None
    t3_stage: bool = False
    c2: bool = False

    def as_evidence(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "deal" and v} | (
            {"deal_stage": self.deal.stage} if self.deal else {}
        )


# --------------------------------------------------------------------------- signals, tier, tag


def compute_signals(db: Session) -> dict[int, Signals]:
    cfg = load_config("tiers")
    thr = float(cfg["t2_engagement_threshold"])
    out: dict[int, Signals] = {}
    contacts = {c.id: c for c in db.scalars(tq(Contact)) if c.status != "merged"}
    for cid in contacts:
        out[cid] = Signals()
    for ev in db.scalars(tq(EngagementEvent, EngagementEvent.contact_id.is_not(None))):
        s = out.get(ev.contact_id)
        if s is None:
            continue
        if ev.type == "reply" and not ev.is_automated:
            s.real_reply = True
        elif ev.type == "attend" and not ev.is_automated:
            if ev.platform == "conference":
                s.conference_met = True
            else:
                s.webinar_attended = True
        elif ev.type == "no_show":
            s.webinar_noshow = True
    for cs in db.scalars(
        tq(ChatSession, ChatSession.contact_id.is_not(None), ChatSession.qualified.is_(True))
    ):
        if cs.contact_id in out:
            out[cs.contact_id].chatbot_lead = True
    for src in db.scalars(tq(ContactSource, ContactSource.platform == "conference")):
        if src.contact_id in out:  # a badge scan / card means the contact was met at the conference
            out[src.contact_id].conference_met = True
    priority = {st: i for i, st in enumerate(cfg["stage_priority"])}
    for d in db.scalars(tq(Deal)):
        s = out.get(d.contact_id)
        if s is None:
            continue
        if s.deal is None or priority.get(d.stage, 99) < priority.get(s.deal.stage, 99):
            s.deal = d
        if d.stage in cfg["t3_stages"]:
            s.t3_stage = True
        if d.stage in cfg["c2_stages"]:
            s.c2 = True
        if d.in_review and d.last_inbound_at is not None and d.stage not in cfg.get("t2_stages", []):
            # An unconfirmed stage call on a thread the contact replied to: hold for a human (C2), never auto-send.
            s.t3_stage = s.c2 = True
    for cid, s in out.items():
        s.engaged = contacts[cid].engagement_score >= thr
    return out


def tier_for(s: Signals) -> int:
    if s.t3_stage:
        return 3
    stage = s.deal.stage if s.deal else None
    if (
        s.real_reply
        or s.webinar_attended
        or s.conference_met
        or s.chatbot_lead
        or s.engaged
        or stage in load_config("tiers").get("t2_stages", ["Silent"])
    ):
        return 2
    return 1


def tag_for(s: Signals, tier: int) -> str:
    stage = s.deal.stage if s.deal else None
    if tier == 3:
        return "supervised"
    for flag, tag in (
        (s.conference_met, "conference"),
        (s.webinar_attended, "webinar_attended"),
        (s.chatbot_lead, "chatbot_lead"),
        (s.real_reply, "reply_followup"),
        (s.engaged, "engaged"),
        (stage == "Silent", "reactivation"),
        (stage == "Lose", "nurture"),
        (s.webinar_noshow, "webinar_noshow"),
    ):
        if flag:
            return tag
    return "intro"


# --------------------------------------------------------------------------- K1 deal type


def _type_from_text(text: str, rules: list[dict], flags: int = re.I) -> str | None:
    counts: Counter[str] = Counter()
    order: list[str] = []
    for r in rules:
        n = len(re.findall(r["pattern"], text, flags if r.get("ignore_case", True) else 0))
        if n:
            counts[r["type"]] += n
            order.append(r["type"])
    if not counts:
        return None
    best = max(counts.values())
    return next(t for t in order if counts[t] == best)


def _thread_type(text: str, cfg: dict) -> str | None:
    counts: Counter[str] = Counter()
    for r in cfg["thread_product_words"]:
        n = len(re.findall(r["pattern"], text, re.I if r.get("ignore_case", True) else 0))
        if n:
            counts[r["type"]] += n
    if not counts:
        return None
    best = max(counts.values())
    return next(r["type"] for r in cfg["thread_product_words"] if counts[r["type"]] == best)


def _llm_fallback(db: Session, contact: Contact) -> tuple[str | None, float]:
    """Optional LLM deal-type guess (only when a model is available); offline returns (None, 0)."""
    try:
        from app import llm

        if not llm.available():
            return None, 0.0
        data = llm.call_json(
            "deal_type",
            "Classify the product interest of a life-science prospect. Answer strict JSON.",
            f"Title: {contact.title}\nResearch focus: {contact.research_focus}",
            '{"deal_type": "OTI|MT_REAGENTS|MT_SERVICES", "confidence": 0.0}',
            db=db,
        )
        if data.get("deal_type") in ("OTI", "MT_REAGENTS", "MT_SERVICES"):
            return data["deal_type"], float(data.get("confidence", 0.5))
    except Exception:  # noqa: BLE001
        pass
    return None, 0.0


def _chat_interest(bundle: Bundle | None, cfg: dict, email_to_cid: dict[str, int]) -> dict[int, str]:
    """contact id -> deal type stated in a chatbot conversation (only for contacts that already exist)."""
    out: dict[int, str] = {}
    convs = ((bundle.chatbot or {}).get("conversations") if bundle else None) or []
    aliases = bundle.domain_aliases if bundle else {}
    for conv in convs:
        text = " ".join(t.get("text", "") for t in conv.get("turns", []) if t.get("role") == "user")
        for m in EMAIL_RE.findall(text):
            cid = email_to_cid.get(normalise_email(m, aliases))
            if cid:
                typ = _type_from_text(text, cfg["topic_map"])
                if typ:
                    out[cid] = typ
                break
    return out


def deal_type_for(
    contact: Contact,
    thread_text: str,
    campaign_topics: list[str],
    joined_topics: list[str],
    chat_type: str | None,
    cfg: dict,
) -> tuple[str | None, str]:
    """K1: thread words -> campaign topic majority -> webinar/conference topic -> chatbot interest."""
    t = _thread_type(thread_text, cfg) if thread_text else None
    if t:
        return t, "thread"
    for topics, label in ((campaign_topics, "campaign"), (joined_topics, "event")):
        votes = Counter(x for x in (_type_from_text(tp, cfg["topic_map"]) for tp in topics if tp) if x)
        if votes:
            best = max(votes.values())
            first = next(
                x
                for x in (_type_from_text(tp, cfg["topic_map"]) for tp in topics if tp)
                if x and votes[x] == best
            )
            return first, label
    if chat_type:
        return chat_type, "chatbot"
    return None, "none"


# --------------------------------------------------------------------------- route_all


def route_all(db: Session, bundle: Bundle | None = None) -> RoutingReport:
    cfg = load_config("tiers")
    cadence = load_config("cadence")["tiers"]
    sig = compute_signals(db)
    contacts = [c for c in db.scalars(tq(Contact)) if c.status != "merged"]
    email_to_cid = {c.email_norm: c.id for c in contacts}
    chat = _chat_interest(bundle, cfg, email_to_cid)

    campaigns = {c.id: c for c in db.scalars(tq(Campaign))}
    ev_topics: dict[int, dict[str, list[str]]] = defaultdict(lambda: {"seq": [], "joined": []})
    for ev in db.scalars(
        tq(EngagementEvent, EngagementEvent.contact_id.is_not(None), EngagementEvent.campaign_id.is_not(None))
    ):
        camp = campaigns.get(ev.campaign_id)
        if camp is None or not camp.topic:
            continue
        key = (
            "seq"
            if camp.kind in ("sequence", "blast")
            else "joined"
            if camp.kind in ("webinar", "conference")
            else None
        )
        if key:
            ev_topics[ev.contact_id][key].append(camp.topic)
    platforms: dict[int, set[str]] = defaultdict(set)
    for s in db.scalars(tq(ContactSource)):
        platforms[s.contact_id].add(s.platform)
    deals_by_contact: dict[int, list[Deal]] = defaultdict(list)
    for d in db.scalars(tq(Deal)):
        deals_by_contact[d.contact_id].append(d)
    deal_text: dict[int, str] = defaultdict(str)
    for th in db.scalars(tq(EmailThread)):
        deal_text[th.deal_id] += (th.subject or "") + "\n"
    for m in db.scalars(tq(EmailMessage)):
        deal_text[m.deal_id] += clean_body(m.body) + "\n"

    buckets = {b.key: b for b in db.scalars(tq(SequenceBucket))}
    rep = RoutingReport()
    for c in contacts:
        s = sig[c.id]
        tier = tier_for(s)
        tag = tag_for(s, tier)
        text = "\n".join(deal_text[d.id] for d in deals_by_contact.get(c.id, []))
        dt, src = deal_type_for(
            c, text, ev_topics[c.id]["seq"], ev_topics[c.id]["joined"], chat.get(c.id), cfg
        )
        if dt is None:
            guess = _type_from_text(f"{c.title or ''} {c.research_focus or ''}", cfg["fallback_words"])
            llm_dt, conf = _llm_fallback(db, c)
            if llm_dt:
                dt, src = llm_dt, f"llm({conf:.2f})"
            elif guess:
                dt, src = guess, "fallback_words"
            else:
                dt, src = cfg["default_deal_type"], "default"
        if tier == 3:
            sender, platform = cfg["t3"]["sender"], cfg["t3"]["platform"]
        elif tier == 2:  # research-specific / nurture sequences go out through Alexa on Apollo
            sender, platform = cfg["t2"]["sender"], cfg["t2"]["platform"]
        else:
            has = platforms.get(c.id, set())
            # Contacts on both platforms: the first platform in `platform_preference` wins (a client question).
            platform = next(
                (p for p in cfg.get("platform_preference", ["apollo", "instantly"]) if p in has),
                cfg["default_platform"],
            )
            sender = cfg["platform_sender"][platform]
        stage = s.deal.stage if s.deal else "Leads"
        key = f"{dt}|T{tier}|{stage}|{sender}|{platform}|{tag}"
        if key not in buckets:
            cad = cadence.get(tier, {}).get("days")
            buckets[key] = add(
                db,
                SequenceBucket(
                    key=key,
                    deal_type=dt,
                    tier=tier,
                    stage=stage,
                    sender_id=sender,
                    cadence_days=cad,
                    platform=platform,
                    tag=tag,
                ),
            )
            rep.buckets += 1
        if (c.tier, c.bucket_key) != (tier, key):
            rep.changed += 1
            add(
                db,
                AuditLog(
                    actor="system",
                    entity="contact",
                    entity_id=str(c.id),
                    event="route",
                    detail_json={
                        "tier": tier,
                        "tag": tag,
                        "bucket_key": key,
                        "deal_type_source": src,
                        "signals": s.as_evidence(),
                    },
                ),
            )
        c.tier, c.deal_type, c.sender_key, c.bucket_key, c.primary_platform = tier, dt, sender, key, platform
        for d in deals_by_contact.get(c.id, []):
            d.deal_type = _thread_type(deal_text[d.id], cfg) or dt
            if d.est_value is None:  # stand-in deal values by product (config), so the forecast has inputs
                d.est_value = cfg.get("est_value_by_deal_type", {}).get(d.deal_type)
        rep.contacts += 1
        rep.by_tier[tier] = rep.by_tier.get(tier, 0) + 1
        rep.by_tag[tag] = rep.by_tag.get(tag, 0) + 1
        rep.by_deal_type[dt] = rep.by_deal_type.get(dt, 0) + 1
        rep.k1_source[src] = rep.k1_source.get(src, 0) + 1
    db.flush()
    return rep


# --------------------------------------------------------------------------- propose_actions


def _guard_check(db: Session, action: dict):
    from app.engine import guards

    return guards.guard_check(db, action)


def _pause_on_platform(db: Session, contact: Contact, enr: Enrollment, reason: str = "") -> dict:
    """Stop the enrolment on the platform through the adapter (guarded + outboxed there)."""
    try:
        from app.engine.adapters import get_adapter

        res = get_adapter(enr.platform).pause_enrolment(contact.id, db=db, reason=reason)
        return {
            "adapter": "ok",
            "result": res if isinstance(res, (dict, list, str, int, type(None))) else str(res),
        }
    except Exception as exc:  # noqa: BLE001 - recorded, never raised: the DB row is still paused
        return {"adapter": f"unavailable: {type(exc).__name__}"}


def _pause(db: Session, c: Contact, enr: Enrollment, reason: str, rule: str, out: list[Action]) -> None:
    note = _pause_on_platform(db, c, enr, reason)
    enr.status, enr.paused_reason = "paused", reason
    act = add(
        db,
        Action(
            contact_id=c.id,
            type="pause",
            tier=c.tier,
            status="executed",
            reason=reason,
            evidence_json=[
                {
                    "rule": rule,
                    "enrollment_id": enr.id,
                    "platform": enr.platform,
                    "external_ref": enr.external_ref,
                }
            ],
            workflow="cycle",
            key=c.bucket_key,
            decided_by="system",
            executed_at=utcnow(),
            payload_json={"enrollment_id": enr.id, "platform": enr.platform, **note},
        ),
    )
    add(
        db,
        AuditLog(
            actor="system",
            entity="enrollment",
            entity_id=str(enr.id),
            event="enrolment_paused",
            detail_json={"contact_id": c.id, "reason": reason, "rule": rule},
        ),
    )
    out.append(act)


def _guarded(db: Session, c: Contact, act: Action, g_action: dict) -> None:
    db.flush()
    res = _guard_check(db, {"contact_id": c.id, **g_action})
    if not res.allowed:
        act.status, act.blocked_guard = "blocked", res.guard
        act.reason = f"{act.reason} | blocked {res.guard}: {res.reason}"


def propose_actions(db: Session, as_of: date) -> list[Action]:
    """Baseline `enrol` per eligible contact plus the pause / draft actions resolving the starting state."""
    cfg = load_config("tiers")
    for row in db.scalars(tq(TenantConfig, TenantConfig.name == "tiers").order_by(TenantConfig.id)):
        cfg = {**cfg, **{k: v for k, v in (row.value_json or {}).items() if not k.startswith("_")}}  # queue toggle
    sig = compute_signals(db)
    active: dict[int, list[Enrollment]] = defaultdict(list)
    for e in db.scalars(tq(Enrollment, Enrollment.status == "active").order_by(Enrollment.id)):
        active[e.contact_id].append(e)
    existing = {(a.contact_id, a.type, a.key) for a in db.scalars(tq(Action, Action.workflow == "cycle"))}
    out: list[Action] = []
    for c in db.scalars(tq(Contact).order_by(Contact.id)):
        if c.status == "merged" or c.tier is None:
            continue
        s, enrs = sig.get(c.id, Signals()), active.get(c.id, [])
        evidence = {
            "tier": c.tier,
            "bucket_key": c.bucket_key,
            "icp_score": c.icp_score,
            "engagement_adjusted": c.engagement_score,
            "signals": s.as_evidence(),
            "as_of": str(as_of),
        }
        if c.status == "suppressed":
            for e in enrs:
                _pause(db, c, e, "suppressed", "U1-U5/G1", out)
            continue
        if c.tier == 3:
            why = "C2: substantive reply or active negotiation" if s.c2 else "Tier 3: supervised only"
            for e in enrs:
                _pause(db, c, e, why, "C2" if s.c2 else "T3", out)
            if enrs and (c.id, "draft", "elmar") not in existing:
                act = add(
                    db,
                    Action(
                        contact_id=c.id,
                        type="draft",
                        tier=3,
                        status="proposed",
                        workflow="cycle",
                        reason="Tier 3: supervised only",
                        key="elmar",
                        evidence_json=[evidence],
                        payload_json={
                            "folder": "outlook_drafts",
                            "sender_key": "elmar",
                            "channel": "outlook",
                        },
                    ),
                )
                _guarded(
                    db,
                    c,
                    act,
                    {
                        "type": "draft",
                        "sender_key": "elmar",
                        "channel": "outlook",
                        "tier": 3,
                        "folder": "outlook_drafts",
                    },
                )
                existing.add((c.id, "draft", "elmar"))
                out.append(act)
            continue
        for e in enrs[1:]:
            _pause(db, c, e, "duplicate active enrolment (kept the first)", "G3", out)
        if not c.bucket_key or (c.id, "enrol", c.bucket_key) in existing:
            continue
        review = cfg["tier1_review"] if c.tier == 1 else cfg["tier2_review"]
        act = add(
            db,
            Action(
                contact_id=c.id,
                type="enrol",
                tier=c.tier,
                status="proposed" if review else "approved",
                workflow="cycle",
                key=c.bucket_key,
                reason=f"Tier {c.tier}: {c.bucket_key.split('|')[-1]}",
                evidence_json=[evidence],
                decided_by=None if review else "system",
                payload_json={
                    "bucket_key": c.bucket_key,
                    "platform": c.primary_platform,
                    "sender_key": c.sender_key,
                },
            ),
        )
        _guarded(
            db,
            c,
            act,
            {"type": "enrol", "sender_key": c.sender_key, "channel": c.primary_platform, "tier": c.tier},
        )
        existing.add((c.id, "enrol", c.bucket_key))
        out.append(act)
    db.flush()
    return out


__all__: list[Any] = ["route_all", "propose_actions", "RoutingReport", "tier_for", "tag_for"]
