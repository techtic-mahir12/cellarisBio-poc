"""Dashboard (S11): the `metrics` block of contracts section 3 plus extra panels, all computed from the DB.

Filters (all optional): date_from, date_to (event time), sender, channel (platform), tier, deal_type, campaign
(campaign external id). Contact filters (sender, tier, deal_type, channel as primary platform) restrict the
contact set; date/campaign/channel also restrict events.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app import config_store
from app.clock import utcnow
from app.models import (
    Action,
    Campaign,
    ChatSession,
    Contact,
    Deal,
    EngagementEvent,
    Organization,
)
from app.tenancy import tq


def _dt(value: Any, end: bool = False) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.max.time() if end else datetime.min.time())
    d = datetime.fromisoformat(str(value))
    if len(str(value)) <= 10 and end:
        d = datetime.combine(d.date(), datetime.max.time())
    return d


class _Data:
    """The filtered working set."""

    def __init__(self, db: Session, f: dict) -> None:
        self.f = f
        contacts = db.scalars(tq(Contact, Contact.status != "merged")).all()
        self.all_contacts = {c.id: c for c in contacts}

        def ok(c: Contact) -> bool:
            return (
                (not f.get("sender") or c.sender_key == f["sender"])
                and (not f.get("tier") or c.tier == int(f["tier"]))
                and (not f.get("deal_type") or c.deal_type == f["deal_type"])
                and (not f.get("channel") or c.primary_platform == f["channel"])
            )

        self.contact_filtered = any(f.get(k) for k in ("sender", "tier", "deal_type", "channel"))
        self.contacts = {i: c for i, c in self.all_contacts.items() if ok(c)}
        self.campaigns = {c.id: c for c in db.scalars(tq(Campaign)).all()}
        df, dt = _dt(f.get("date_from")), _dt(f.get("date_to"), end=True)
        camp_ids = (
            {i for i, c in self.campaigns.items() if c.external_id == f["campaign"]}
            if f.get("campaign")
            else None
        )
        events = []
        for e in db.scalars(tq(EngagementEvent)).all():
            if df and e.ts < df or dt and e.ts > dt:
                continue
            if camp_ids is not None and e.campaign_id not in camp_ids:
                continue
            if f.get("channel") and e.platform != f["channel"]:
                continue
            if self.contact_filtered and e.contact_id not in self.contacts:
                continue
            events.append(e)
        self.events = events
        deals = db.scalars(tq(Deal)).all()
        self.deals = [
            d
            for d in deals
            if d.contact_id in self.all_contacts
            and (not self.contact_filtered or d.contact_id in self.contacts)
            and (not f.get("deal_type") or d.deal_type == f["deal_type"])
        ]


def _distinct(events: list[EngagementEvent], etype: str) -> int:
    return len(
        {e.contact_id if e.contact_id is not None else e.external_id for e in events if e.type == etype}
    )


def _delivery(events: list[EngagementEvent]) -> dict:
    c = Counter()
    for e in events:
        if e.type == "delivered":
            c["delivered"] += 1
        elif e.type in ("open", "click", "reply"):
            c[f"{e.type}s_raw"] += 1
            if not e.is_automated:
                c[f"{e.type}s_adjusted"] += 1
    return {k: c[k] for k in ("delivered", "opens_raw", "opens_adjusted", "clicks_raw", "clicks_adjusted")}


def _metrics(db: Session, d: _Data, cfg: dict) -> dict:
    stages = cfg.get("stages", [])
    pipeline = {s: 0 for s in stages}
    for deal in d.deals:
        pipeline[deal.stage] = pipeline.get(deal.stage, 0) + 1
    by_camp: dict[int, list[EngagementEvent]] = defaultdict(list)
    for e in d.events:
        if e.campaign_id:
            by_camp[e.campaign_id].append(e)
    kinds = set(cfg.get("delivery_campaign_kinds", ["sequence", "blast"]))
    delivery = {
        c.external_id: _delivery(by_camp.get(c.id, []))
        for c in d.campaigns.values()
        if c.kind in kinds and (not d.f.get("campaign") or c.external_id == d.f["campaign"])
    }
    zoom = [e for e in d.events if e.platform == "zoom"]
    sessions = db.scalars(tq(ChatSession)).all()
    if d.contact_filtered:
        sessions = [s for s in sessions if s.contact_id in d.contacts]
    return {
        "unique_contacts": len(d.contacts) if d.contact_filtered else len(d.all_contacts),
        "pipeline_by_stage": pipeline,
        "campaign_delivery": delivery,
        "webinar": {
            "registrants": _distinct(zoom, "register"),
            "attendees": _distinct(zoom, "attend"),
            "no_shows": _distinct(zoom, "no_show"),
            "qa_askers": _distinct(zoom, "qa"),
        },
        "chatbot": {
            "leads": sum(1 for s in sessions if s.qualified),
            "escalations": sum(1 for s in sessions if s.escalated),
        },
    }


def _prospecting(db: Session, d: _Data, cfg: dict) -> list[dict]:
    org_names = {o.id: o.name for o in db.scalars(tq(Organization)).all()}
    ranked = sorted(
        (c for c in d.contacts.values() if c.status == "active"),
        key=lambda c: (-(c.icp_score or 0), -(c.engagement_score or 0), c.email_norm),
    )
    top = ranked[: cfg.get("prospecting_top_n", 10)]
    return [
        {
            "contact_id": c.id,
            "name": f"{c.first_name} {c.last_name}".strip(),
            "email": c.email_norm,
            "org": org_names.get(c.org_id or 0),
            "tier": c.tier,
            "deal_type": c.deal_type,
            "icp_score": round(c.icp_score or 0, 1),
            "engagement_raw": round(c.engagement_raw or 0, 2),
            "engagement_adjusted": round(c.engagement_score or 0, 2),
        }
        for c in top
    ]


def _campaign_panel(d: _Data) -> list[dict]:
    by_camp: dict[int, list[EngagementEvent]] = defaultdict(list)
    for e in d.events:
        if e.campaign_id:
            by_camp[e.campaign_id].append(e)
    out = []
    for c in sorted(d.campaigns.values(), key=lambda c: (c.platform, c.external_id)):
        if d.f.get("campaign") and c.external_id != d.f["campaign"]:
            continue
        evs = by_camp.get(c.id, [])
        row = {
            "campaign": c.external_id,
            "name": c.name,
            "platform": c.platform,
            "kind": c.kind,
            "topic": c.topic,
            **_delivery(evs),
        }
        row["replies_raw"] = sum(1 for e in evs if e.type == "reply")
        row["replies_adjusted"] = sum(1 for e in evs if e.type == "reply" and not e.is_automated)
        row["automated_events"] = sum(1 for e in evs if e.is_automated)
        out.append(row)
    return out


def _webinar_panel(d: _Data) -> dict:
    zoom = [e for e in d.events if e.platform == "zoom"]
    minutes = [float((e.payload_json or {}).get("minutes_attended") or 0) for e in zoom if e.type == "attend"]
    reg, att = _distinct(zoom, "register"), _distinct(zoom, "attend")
    return {
        "registrants": reg,
        "attendees": att,
        "no_shows": _distinct(zoom, "no_show"),
        "qa_askers": _distinct(zoom, "qa"),
        "attendance_rate": round(att / reg, 3) if reg else None,
        "avg_minutes_attended": round(sum(minutes) / len(minutes), 1) if minutes else None,
    }


def _chatbot_panel(db: Session, d: _Data, cfg: dict) -> dict:
    sessions = db.scalars(tq(ChatSession).order_by(ChatSession.id)).all()
    if d.contact_filtered:
        sessions = [s for s in sessions if s.contact_id in d.contacts]
    leads = [
        {
            "session_id": s.id,
            "contact_id": s.contact_id,
            "qualified": s.qualified,
            "escalated": s.escalated,
            "lead": s.lead_json or {},
        }
        for s in sessions
    ][: cfg.get("chatbot_leads_limit", 50)]
    return {
        "sessions": len(sessions),
        "qualified": sum(1 for s in sessions if s.qualified),
        "escalated": sum(1 for s in sessions if s.escalated),
        "leads": leads,
    }


def _tasks_panel(db: Session, d: _Data, cfg: dict) -> dict:
    tasks = [
        a
        for a in db.scalars(
            tq(Action, Action.type.in_(["task", "linkedin_task"])).order_by(Action.id.desc())
        ).all()
        if not d.contact_filtered or a.contact_id in d.contacts
    ]
    return {
        "total": len(tasks),
        "by_status": dict(Counter(a.status for a in tasks)),
        "by_kind": dict(Counter(a.key for a in tasks)),
        "recent": [
            {
                "action_id": a.id,
                "contact_id": a.contact_id,
                "kind": a.key,
                "status": a.status,
                "workflow": a.workflow,
                "reason": a.reason,
                "contact": (
                    d.all_contacts[a.contact_id].email_norm if a.contact_id in d.all_contacts else None
                ),
            }
            for a in tasks[: cfg.get("tasks_limit", 50)]
        ],
    }


def _conversion(d: _Data, cfg: dict) -> dict:
    funnel = cfg.get("funnel_stages", [])
    idx = {s: i for i, s in enumerate(funnel)}
    idx["Old clients"] = idx.get("Win", len(funnel) - 1)
    reached = [0] * len(funnel)
    for deal in d.deals:
        i = idx.get(deal.stage)
        if i is None:
            continue
        for j in range(i + 1):
            reached[j] += 1
    steps = []
    for i, s in enumerate(funnel):
        nxt = reached[i + 1] if i + 1 < len(funnel) else None
        steps.append(
            {
                "stage": s,
                "reached": reached[i],
                "to_next_rate": round(nxt / reached[i], 3) if nxt is not None and reached[i] else None,
            }
        )
    total = len(d.deals)
    won = sum(1 for x in d.deals if x.stage in ("Win", "Old clients"))
    return {"funnel": steps, "deals": total, "won": won, "win_rate": round(won / total, 3) if total else None}


def _forecast(d: _Data, cfg: dict) -> dict:
    excluded = set(cfg.get("open_stages_excluded_from_forecast", []))
    total, by_stage, used, missing = 0.0, defaultdict(float), 0, 0
    for deal in d.deals:
        if deal.stage in excluded:
            continue
        if deal.est_value is None or deal.win_prob is None:
            missing += 1
            continue
        v = deal.est_value * deal.win_prob
        total += v
        by_stage[deal.stage] += v
        used += 1
    return {
        "expected_value": round(total, 2),
        "deals_used": used,
        "deals_missing_value_or_prob": missing,
        "by_stage": {k: round(v, 2) for k, v in by_stage.items()},
        "formula": "sum(est_value x win_prob), open deals",
    }


def get_dashboard(db: Session, filters: dict | None = None) -> dict:
    """`{"metrics": {...S11...}, "refreshed_at", "errors", "filters", ...extra panels}`."""
    f = {k: v for k, v in (filters or {}).items() if v not in (None, "")}
    cfg = config_store.get("dashboard", db)
    errors: list[str] = []
    d = _Data(db, f)
    out: dict[str, Any] = {"filters": f}

    def panel(name: str, fn, default):
        try:
            out[name] = fn()
        except Exception as exc:  # one broken panel must not blank the dashboard
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            out[name] = default

    panel("metrics", lambda: _metrics(db, d, cfg), {})
    panel("prospecting", lambda: _prospecting(db, d, cfg), [])
    from app.engine import domain_check

    panel("sender_health", lambda: domain_check.sender_health(db), {})
    panel("campaigns", lambda: _campaign_panel(d), [])
    panel("webinar", lambda: _webinar_panel(d), {})
    panel("chatbot", lambda: _chatbot_panel(db, d, cfg), {})
    panel("tasks", lambda: _tasks_panel(db, d, cfg), {})
    panel("pipeline_conversion", lambda: _conversion(d, cfg), {})
    panel("forecast", lambda: _forecast(d, cfg), {})
    panel("actions", lambda: dict(Counter(a.status for a in db.scalars(tq(Action)).all())), {})
    out["refreshed_at"] = utcnow().isoformat(timespec="seconds")
    out["errors"] = errors
    return out
