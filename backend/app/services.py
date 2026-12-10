"""The one service layer used by the API, the MCP server and the eval harness (contracts section 4).

Functions take a `db` session and return plain dicts. Domain errors: `NotFound` (-> 404) and
`InvalidTransition` (-> 409). Outbound execution always goes through the platform adapters, which call
`guard_check` themselves, so guards apply identically from the web app, Claude and the eval replay.
"""

from __future__ import annotations

import importlib
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app import audit as _audit
from app.clock import utcnow
from app.engine import cycle as _cycle
from app.engine import dashboard as _dashboard
from app.engine import domain_check as _domain
from app.engine import workflows as _workflows
from app.models import (
    Action,
    AuditLog,
    Campaign,
    ConferenceLead,
    Contact,
    ContactSource,
    Deal,
    Draft,
    EmailMessage,
    EmailThread,
    EngagementEvent,
    Enrollment,
    MergeLog,
    Organization,
    SequenceBucket,
    StageChange,
    Suppression,
)
from app.tenancy import add, tq

REPO_ROOT = Path(__file__).resolve().parents[2]
STAGES = ["Leads", "Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Lose", "Silent", "Old clients"]


class NotFound(LookupError):
    pass


class InvalidTransition(ValueError):
    pass


def _dep(name: str) -> Any:
    return importlib.import_module(f"app.engine.{name}")


FALLBACK_DATASETS = ("data/ext/test", "data/ext/dev")


def default_dataset_dir() -> Path:
    """The folder the app loads. `DATASET_DIR` (absolute, or relative to the repo root) wins
    when it exists; a wrong value is logged and the supplied test data is used, not an error per request."""
    import logging

    wanted = os.environ.get("DATASET_DIR")
    if wanted:
        p = Path(wanted).expanduser()
        cand = p if p.is_absolute() else REPO_ROOT / p
        if (cand / "fixtures").is_dir():
            return cand.resolve()
        logging.getLogger(__name__).warning(
            "DATASET_DIR=%s has no fixtures/ folder (relative paths start at the repo root); using default",
            wanted,
        )
    for rel in FALLBACK_DATASETS:
        if (REPO_ROOT / rel / "fixtures").is_dir():
            return REPO_ROOT / rel
    return REPO_ROOT / FALLBACK_DATASETS[0]


# ---------------------------------------------------------------- orchestration -------------------------
def run_cycle(db: Session, dataset_dir: str | Path | None = None, trigger: str = "button") -> dict:
    out = _cycle.run_cycle(db, dataset_dir or default_dataset_dir(), trigger)
    _dashboard.clear_dashboard_cache()
    return out


def run_workflow(
    db: Session,
    name: str,
    dataset_dir: str | Path | None = None,
    params: dict | None = None,
    actor: str = "user",
) -> dict:
    try:
        out = _workflows.run_workflow(db, name, dataset_dir or default_dataset_dir(), params)
    except ValueError as exc:
        raise NotFound(str(exc)) from exc
    _audit.log(
        db,
        actor,
        "workflow",
        out["workflow"],
        "workflow_run",
        {k: out[k] for k in ("created", "duplicates_skipped", "by_type")},
    )
    db.commit()
    return out


# ---------------------------------------------------------------- actions ----------------------------------
def _draft_for_action(db: Session, action_id: int) -> Draft | None:
    return db.scalars(tq(Draft, Draft.action_id == action_id).order_by(Draft.id.desc())).first()


def _contact_label(c: Contact | None) -> dict:
    if c is None:
        return {"id": None, "name": None, "email": None}
    return {
        "id": c.id,
        "name": f"{c.first_name} {c.last_name}".strip(),
        "email": c.email_norm,
        "tier": c.tier,
        "status": c.status,
    }


def action_dict(
    db: Session,
    a: Action,
    with_draft: bool = True,
    contacts: dict[int, Contact] | None = None,
    drafts: dict[int, Draft] | None = None,
) -> dict:
    """`contacts` / `drafts`: optional pre-loaded lookups, so a list of actions costs 3 queries, not 2n."""
    c = contacts.get(a.contact_id) if contacts is not None else db.get(Contact, a.contact_id)
    if not with_draft:
        d = None
    elif drafts is not None:
        d = drafts.get(a.id)
    else:
        d = _draft_for_action(db, a.id)
    payload = a.payload_json or {}
    return {
        "id": a.id,
        "type": a.type,
        "status": a.status,
        "workflow": a.workflow,
        "key": a.key,
        "tier": a.tier if a.tier is not None else (c.tier if c else None),
        "reason": a.reason,
        "evidence": a.evidence_json or [],
        "payload": payload,
        "sender_key": payload.get("sender_key")
        or ("elmar" if a.type in ("task", "draft", "linkedin_task") else (c.sender_key if c else None)),
        "contact": _contact_label(c),
        "deal_id": a.deal_id,
        "blocked_guard": a.blocked_guard,
        "decided_by": a.decided_by,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "executed_at": a.executed_at.isoformat() if a.executed_at else None,
        "draft": None
        if d is None
        else {
            "id": d.id,
            "voice": d.voice,
            "subject": d.subject,
            "body": d.body,
            "folder": d.folder,
            "grounding_ok": d.grounding_ok,
            "is_template": d.is_template,
            "cited_message_ids": d.cited_message_ids,
        },
    }


def _get_action(db: Session, action_id: int) -> Action:
    a = db.scalars(tq(Action, Action.id == action_id)).first()
    if a is None:
        raise NotFound(f"action {action_id} not found")
    return a


def list_actions(
    db: Session,
    status: str | None = None,
    workflow: str | None = None,
    sender: str | None = None,
    tier: int | None = None,
    type: str | None = None,
    limit: int = 1000,
) -> list[dict]:
    q = tq(Action).order_by(Action.id)
    if status:
        q = q.where(Action.status == status)
    if workflow:
        q = q.where(Action.workflow == workflow)
    if tier:
        q = q.where(Action.tier == tier)
    if type:
        q = q.where(Action.type == type)
    actions = db.scalars(q).all()
    contact_ids = {a.contact_id for a in actions}
    contacts = (
        {c.id: c for c in db.scalars(tq(Contact, Contact.id.in_(contact_ids)))} if contact_ids else {}
    )
    action_ids = [a.id for a in actions]
    drafts: dict[int, Draft] = {}
    if action_ids:
        for d in db.scalars(tq(Draft, Draft.action_id.in_(action_ids)).order_by(Draft.id)):
            drafts[d.action_id] = d  # ascending id, so the newest draft wins
    out = [action_dict(db, a, contacts=contacts, drafts=drafts) for a in actions]
    if sender:
        out = [a for a in out if a["sender_key"] == sender]
    return out[:limit]


def _is_ok(res: dict) -> bool:
    return bool(res.get("ok", not res.get("blocked", False)))


def _bucket_for(db: Session, key: str, platform: str | None) -> SequenceBucket:
    b = db.scalars(tq(SequenceBucket, SequenceBucket.key == key)).first()
    if b is not None:
        return b
    parts = key.split("|")
    if len(parts) == 6 and parts[1][:1] == "T" and parts[1][1:].isdigit():
        deal_type, tier, stage, sender, plat, tag = (
            parts[0],
            int(parts[1][1:]),
            parts[2],
            parts[3],
            parts[4],
            parts[5],
        )
    else:
        deal_type, tier, stage, sender, plat, tag = parts[0], 1, "Leads", "", platform or "apollo", "intro"
    b = add(
        db,
        SequenceBucket(
            key=key, deal_type=deal_type, tier=tier, stage=stage, sender_id=sender, platform=plat, tag=tag
        ),
    )
    db.flush()
    return b


def _execute(db: Session, a: Action, actor: str) -> dict:
    """Run an approved action through the guarded adapter path; sets executed/blocked on the row."""
    from app.engine.adapters import get_adapter
    from app.engine.guards import GuardResult, record_block

    c = db.get(Contact, a.contact_id)
    payload = a.payload_json or {}
    sender = payload.get("sender_key") or (c.sender_key if c else None)
    tier = c.tier if c is not None else a.tier
    draft = _draft_for_action(db, a.id)
    subject = (draft.subject if draft else payload.get("subject")) or ""
    body = (draft.body if draft else payload.get("body")) or ""
    channel = payload.get("channel") or (c.primary_platform if c else None) or "apollo"
    kw = {"db": db, "sender_key": sender, "tier": tier}
    if a.type == "enrol":
        res = get_adapter(channel).enrol(a.contact_id, a.key or (c.bucket_key if c else ""), **kw)
    elif a.type == "send":
        res = get_adapter(channel).send(a.contact_id, subject, body, **kw)
    elif a.type == "draft":
        res = get_adapter("outlook").create_draft(
            a.contact_id, subject, body, folder=(draft.folder if draft else "outlook_drafts"), **kw
        )
    elif a.type == "linkedin_task":
        res = get_adapter("linkedin").create_task(a.contact_id, a.key or "linkedin", a.reason or "", **kw)
    elif a.type == "task":
        res = get_adapter("outlook").create_task(a.contact_id, a.key or "task", a.reason or "", **kw)
    elif a.type in ("pause", "pause_enrolment"):
        res = get_adapter(channel).pause_enrolment(a.contact_id, db=db, reason=a.reason, sender_key=sender)
    else:
        raise InvalidTransition(f"unknown action type {a.type!r}")

    if _is_ok(res):
        a.status, a.executed_at = "executed", utcnow()
        _after_execute(db, a, c, channel)
        _audit.log(
            db,
            actor,
            "action",
            a.id,
            "action_executed",
            {"type": a.type, "key": a.key, "contact_id": a.contact_id},
        )
    else:
        record_block(db, a, GuardResult(False, res.get("guard"), res.get("reason", "blocked")))
        _audit.log(
            db,
            actor,
            "action",
            a.id,
            "action_blocked",
            {"guard": res.get("guard"), "reason": res.get("reason"), "type": a.type},
        )
    return res


def _after_execute(db: Session, a: Action, c: Contact | None, channel: str) -> None:
    """Mirror the platform effect in our own tables."""
    if a.type == "enrol" and a.key:
        b = _bucket_for(db, a.key, channel)
        add(
            db,
            Enrollment(
                contact_id=a.contact_id,
                bucket_id=b.id,
                platform=channel,
                external_ref=a.key,
                status="active",
                next_step_at=None,
            ),
        )
    elif a.type in ("pause", "pause_enrolment"):
        for e in db.scalars(
            tq(Enrollment, Enrollment.contact_id == a.contact_id, Enrollment.status == "active")
        ):
            e.status, e.paused_reason = "paused", (a.reason or "paused by action")[:80]


def approve_action(db: Session, action_id: int, actor: str = "user") -> dict:
    a = _get_action(db, action_id)
    if a.status != "proposed":
        raise InvalidTransition(f"action {action_id} is {a.status}; only proposed actions can be approved")
    a.status, a.decided_by = "approved", actor[:20]
    _audit.log(db, actor, "action", a.id, "action_approved", {"type": a.type, "key": a.key})
    error = None
    try:
        _execute(db, a, actor)
    except Exception as exc:  # leave it approved so it can be retried; never a 500 for an adapter failure
        error = f"{type(exc).__name__}: {exc}"
        _audit.log(db, actor, "action", a.id, "execution_error", {"error": error})
    db.commit()
    out = action_dict(db, a)
    out["error"] = error
    return out


def reject_action(db: Session, action_id: int, actor: str = "user", reason: str | None = None) -> dict:
    a = _get_action(db, action_id)
    if a.status != "proposed":
        raise InvalidTransition(f"action {action_id} is {a.status}; only proposed actions can be rejected")
    a.status, a.decided_by = "rejected", actor[:20]
    if reason:
        a.payload_json = {**(a.payload_json or {}), "reject_reason": reason}
    _audit.log(db, actor, "action", a.id, "action_rejected", {"reason": reason})
    db.commit()
    return action_dict(db, a)


def edit_action(db: Session, action_id: int, patch: dict, actor: str = "user") -> dict:
    """Edit a proposed action: reason, key, payload (merged), and the linked draft's subject/body."""
    a = _get_action(db, action_id)
    if a.status != "proposed":
        raise InvalidTransition(f"action {action_id} is {a.status}; only proposed actions can be edited")
    if "reason" in patch:
        a.reason = patch["reason"]
    if "key" in patch:
        a.key = patch["key"]
    if patch.get("payload"):
        a.payload_json = {**(a.payload_json or {}), **patch["payload"]}
    d = _draft_for_action(db, a.id)
    if d is not None:
        for f in ("subject", "body"):
            if f in patch and patch[f] is not None:
                setattr(d, f, patch[f])
    _audit.log(db, actor, "action", a.id, "action_edited", {"fields": sorted(patch)})
    db.commit()
    return action_dict(db, a)


def approve_all(db: Session, actor: str = "user") -> dict:
    ids = [a.id for a in db.scalars(tq(Action, Action.status == "proposed").order_by(Action.id)).all()]
    counts = {"executed": 0, "blocked": 0, "approved": 0}
    errors = []
    for i in ids:
        r = approve_action(db, i, actor)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r.get("error"):
            errors.append({"action_id": i, "error": r["error"]})
    return {"processed": len(ids), **counts, "errors": errors}


def attempt_action(
    db: Session,
    email: str,
    type: str,
    sender_key: str,
    channel: str,
    actor: str = "system",
    domain: str | None = None,
) -> dict:
    """Replay one outbound attempt: create the Action, guard-check it, execute only if allowed."""
    from app.engine.guards import GuardResult, guard_check, record_block

    email_norm = _dep("identity").normalise_email(email, {})
    c = db.scalars(tq(Contact, Contact.email_norm == email_norm, Contact.status != "merged")).first()
    if c is None:
        return {"allowed": False, "guard": None, "reason": f"unknown contact {email_norm}", "action_id": None}
    a = add(
        db,
        Action(
            contact_id=c.id,
            type=type,
            tier=c.tier,
            status="approved",
            workflow="attempt",
            key=c.bucket_key if type == "enrol" else type,
            decided_by=actor[:20],
            reason=f"attempted {type} via {channel} as {sender_key}",
            payload_json={
                "sender_key": sender_key,
                "channel": channel,
                **({"domain": domain} if domain else {}),
            },
        ),
    )
    db.flush()
    res = guard_check(
        db,
        {
            "contact_id": c.id,
            "type": type,
            "sender_key": sender_key,
            "channel": channel,
            "tier": c.tier,
            **({"domain": domain} if domain else {}),
        },
    )
    if not res.allowed:
        record_block(db, a, GuardResult(False, res.guard, res.reason))
        _audit.log(db, actor, "action", a.id, "attempt_blocked", {"guard": res.guard, "reason": res.reason})
        db.commit()
        return {"allowed": False, "guard": res.guard, "reason": res.reason, "action_id": a.id}
    try:
        out = _execute(db, a, actor)
    except Exception as exc:
        db.commit()
        return {"allowed": False, "guard": None, "reason": f"execution error: {exc}", "action_id": a.id}
    db.commit()
    return {
        "allowed": _is_ok(out),
        "guard": out.get("guard"),
        "reason": out.get("reason", "ok"),
        "action_id": a.id,
    }


# ---------------------------------------------------------------- suppression
def suppress_contact(db: Session, email: str, reason: str = "manual", actor: str = "user") -> dict:
    suppression = _dep("suppression")
    email_norm = _dep("identity").normalise_email(email, {})
    contact = db.scalars(tq(Contact, Contact.email_norm == email_norm, Contact.status != "merged")).first()
    stopped = 0
    if contact is not None:
        stopped = len(
            db.scalars(
                tq(Enrollment, Enrollment.contact_id == contact.id, Enrollment.status == "active")
            ).all()
        )
    suppression.suppress(db, email_norm, reason, None, actor)  # flags contacts, pauses active enrolments
    if contact is not None:
        contact.status = "suppressed"
    _audit.log(
        db,
        actor,
        "contact",
        contact.id if contact else email_norm,
        "suppressed",
        {"email": email_norm, "reason": reason, "enrolments_stopped": stopped},
    )
    db.commit()
    return {
        "email": email_norm,
        "suppressed": True,
        "reason": reason,
        "contact_id": contact.id if contact else None,
        "enrolments_stopped": stopped,
    }


# ---------------------------------------------------------------- contacts ---------------------------------
def _contact_row(db: Session, c: Contact, orgs: dict[int, str]) -> dict:
    return {
        "id": c.id,
        "name": f"{c.first_name} {c.last_name}".strip(),
        "email": c.email_norm,
        "title": c.title,
        "org": orgs.get(c.org_id or 0),
        "status": c.status,
        "tier": c.tier,
        "deal_type": c.deal_type,
        "sender_key": c.sender_key,
        "bucket_key": c.bucket_key,
        "primary_platform": c.primary_platform,
        "icp_score": round(c.icp_score or 0, 1),
        "engagement_raw": round(c.engagement_raw or 0, 2),
        "engagement_adjusted": round(c.engagement_score or 0, 2),
    }


def search_contacts(
    db: Session,
    q: str | None = None,
    tier: int | None = None,
    deal_type: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    sender: str | None = None,
    platform: str | None = None,
    webinar_attended: bool | None = None,
    attended_since: date | datetime | str | None = None,
    engaged: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict]:
    stmt = tq(Contact, Contact.status != "merged")
    if tier:
        stmt = stmt.where(Contact.tier == int(tier))
    if deal_type:
        stmt = stmt.where(Contact.deal_type == deal_type)
    if status:
        stmt = stmt.where(Contact.status == status)
    if sender:
        stmt = stmt.where(Contact.sender_key == sender)
    if platform:
        stmt = stmt.where(Contact.primary_platform == platform)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(Contact.email_norm.ilike(like), Contact.first_name.ilike(like), Contact.last_name.ilike(like))
        )
    contacts = db.scalars(stmt.order_by(Contact.id)).all()
    if stage:
        ids = {d.contact_id for d in db.scalars(tq(Deal, Deal.stage == stage))}
        contacts = [c for c in contacts if c.id in ids]
    if webinar_attended is not None or attended_since:
        evq = tq(EngagementEvent, EngagementEvent.type == "attend", EngagementEvent.platform == "zoom")
        if attended_since:
            since = (
                attended_since
                if isinstance(attended_since, datetime)
                else datetime.fromisoformat(str(attended_since))
            )
            evq = evq.where(EngagementEvent.ts >= since)
        att = {e.contact_id for e in db.scalars(evq)}
        want = True if attended_since and webinar_attended is None else webinar_attended
        contacts = [c for c in contacts if (c.id in att) == want]
    if engaged is not None:
        contacts = [c for c in contacts if ((c.engagement_score or 0) > 0) == engaged]
    orgs = {o.id: o.name for o in db.scalars(tq(Organization))}
    return [_contact_row(db, c, orgs) for c in contacts[offset : offset + limit]]


def get_contact(db: Session, contact_id: int) -> dict:
    c = db.scalars(tq(Contact, Contact.id == contact_id)).first()
    if c is None:
        raise NotFound(f"contact {contact_id} not found")
    orgs = {o.id: o.name for o in db.scalars(tq(Organization, Organization.id == (c.org_id or 0)))}
    events = db.scalars(
        tq(EngagementEvent, EngagementEvent.contact_id == c.id).order_by(EngagementEvent.ts)
    ).all()
    supp = db.scalars(tq(Suppression, Suppression.email_norm == c.email_norm)).all()
    return {
        **_contact_row(db, c, orgs),
        "first_name": c.first_name,
        "last_name": c.last_name,
        "seniority": c.seniority,
        "research_focus": c.research_focus,
        "target_class": c.target_class,
        "sources": [
            {
                "platform": s.platform,
                "external_id": s.external_id,
                "first_seen": s.first_seen.isoformat() if s.first_seen else None,
                "raw": s.raw_json,
            }
            for s in db.scalars(tq(ContactSource, ContactSource.contact_id == c.id))
        ],
        "suppression": {
            "suppressed": c.status == "suppressed" or bool(supp),
            "records": [
                {
                    "reason": s.reason,
                    "source_platform": s.source_platform,
                    "at": s.created_at.isoformat() if s.created_at else None,
                }
                for s in supp
            ],
        },
        "scores": {
            "icp": round(c.icp_score or 0, 1),
            "engagement_raw": round(c.engagement_raw or 0, 2),
            "engagement_adjusted": round(c.engagement_score or 0, 2),
        },
        "event_counts": {
            "total": len(events),
            "automated": sum(1 for e in events if e.is_automated),
            "by_type_raw": _count_by(events, False),
            "by_type_adjusted": _count_by(events, True),
        },
        "recent_events": [
            {
                "id": e.id,
                "type": e.type,
                "platform": e.platform,
                "ts": e.ts.isoformat(),
                "is_automated": e.is_automated,
                "automated_rule": e.automated_rule,
            }
            for e in events[-20:]
        ],
        "deals": [
            {"id": d.id, "stage": d.stage, "deal_type": d.deal_type, "win_prob": d.win_prob}
            for d in db.scalars(tq(Deal, Deal.contact_id == c.id))
        ],
        "enrolments": _enrol_list(db, c.id),
        "actions": [
            action_dict(db, a, with_draft=False)
            for a in db.scalars(tq(Action, Action.contact_id == c.id).order_by(Action.id))
        ],
        "merges": [
            {
                "kept_id": m.kept_id,
                "merged_id": m.merged_id,
                "rule": m.rule_id,
                "score": m.score,
                "decided_by": m.decided_by,
            }
            for m in db.scalars(tq(MergeLog, or_(MergeLog.kept_id == c.id, MergeLog.merged_id == c.id)))
        ],
    }


def _count_by(events: list[EngagementEvent], adjusted: bool) -> dict:
    out: dict[str, int] = {}
    for e in events:
        if adjusted and e.is_automated:
            continue
        out[e.type] = out.get(e.type, 0) + 1
    return out


def _enrol_dict(
    e: Enrollment, buckets: dict[int, str] | None = None, campaigns: dict[str, str] | None = None
) -> dict:
    """`buckets`: bucket id -> key, so the page can say which sequence (not only the platform);
    `campaigns`: campaign external id -> name, for enrolments imported from a platform campaign."""
    key = (buckets or {}).get(e.bucket_id or 0)
    parts = (key or "").split("|")
    name = (campaigns or {}).get(parts[2]) if len(parts) == 3 and parts[0] == "campaign" else None
    return {
        "id": e.id,
        "platform": e.platform,
        "status": e.status,
        "external_ref": e.external_ref,
        "bucket_id": e.bucket_id,
        "bucket_key": key,
        "campaign_name": name,
        "paused_reason": e.paused_reason,
        "next_step_at": e.next_step_at.isoformat() if e.next_step_at else None,
    }


# ---------------------------------------------------------------- deals ------------------------------------
def _bucket_keys(db: Session, enrolments: list[Enrollment]) -> dict[int, str]:
    ids = {e.bucket_id for e in enrolments if e.bucket_id}
    if not ids:
        return {}
    return {b.id: b.key for b in db.scalars(tq(SequenceBucket, SequenceBucket.id.in_(ids)))}


def _enrol_list(db: Session, contact_id: int) -> list[dict]:
    rows = db.scalars(tq(Enrollment, Enrollment.contact_id == contact_id).order_by(Enrollment.id)).all()
    buckets = _bucket_keys(db, list(rows))
    ext = {k.split("|")[2] for k in buckets.values() if k.startswith("campaign|") and k.count("|") == 2}
    campaigns: dict[str, str] = {}
    if ext:
        campaigns = {c.external_id: c.name for c in db.scalars(tq(Campaign, Campaign.external_id.in_(ext)))}
    return [_enrol_dict(e, buckets, campaigns) for e in rows]


def _org_names(db: Session, contacts: dict[int, Contact]) -> dict[int, str]:
    ids = {c.org_id for c in contacts.values() if c.org_id}
    return {o.id: o.name for o in db.scalars(tq(Organization, Organization.id.in_(ids)))} if ids else {}


def _deal_row(
    db: Session, d: Deal, contacts: dict[int, Contact], orgs: dict[int, str] | None = None
) -> dict:
    c = contacts.get(d.contact_id)
    if orgs is None:
        orgs = _org_names(db, {c.id: c} if c else {})
    return {
        "id": d.id,
        "contact_id": d.contact_id,
        "contact_name": f"{c.first_name} {c.last_name}".strip() if c else None,
        "contact_email": c.email_norm if c else None,
        "organization": orgs.get(c.org_id or 0) if c else None,
        "tier": c.tier if c else None,
        "stage": d.stage,
        "deal_type": d.deal_type,
        "stage_confidence": d.stage_confidence,
        "ambiguous": d.ambiguous,
        "in_review": d.in_review,
        "win_prob": d.win_prob,
        "est_value": d.est_value,
        "thread_ref": d.thread_ref,
        "last_inbound_at": d.last_inbound_at.isoformat() if d.last_inbound_at else None,
    }


def list_deals(
    db: Session,
    stage: str | None = None,
    deal_type: str | None = None,
    tier: int | None = None,
    in_review: bool | None = None,
) -> list[dict]:
    stmt = tq(Deal).order_by(Deal.id)
    if stage:
        stmt = stmt.where(Deal.stage == stage)
    if deal_type:
        stmt = stmt.where(Deal.deal_type == deal_type)
    if in_review is not None:
        stmt = stmt.where(Deal.in_review == in_review)
    contacts = {c.id: c for c in db.scalars(tq(Contact))}
    orgs = _org_names(db, contacts)
    rows = [_deal_row(db, d, contacts, orgs) for d in db.scalars(stmt)]
    return [r for r in rows if not tier or r["tier"] == int(tier)]


def get_deal(db: Session, deal_id: int) -> dict:
    d = db.scalars(tq(Deal, Deal.id == deal_id)).first()
    if d is None:
        raise NotFound(f"deal {deal_id} not found")
    contacts = {c.id: c for c in db.scalars(tq(Contact, Contact.id == d.contact_id))}
    msgs = db.scalars(tq(EmailMessage, EmailMessage.deal_id == d.id).order_by(EmailMessage.sent_at)).all()
    changes = db.scalars(tq(StageChange, StageChange.deal_id == d.id).order_by(StageChange.id)).all()
    quotes: dict[str, list[str]] = {}
    for sc in changes:
        for ev in sc.evidence_json or []:
            quotes.setdefault(str(ev.get("message_id")), []).append(ev.get("quote", ""))
    actions = db.scalars(tq(Action, or_(Action.deal_id == d.id, Action.contact_id == d.contact_id))).all()
    action_ids = [a.id for a in actions]
    drafts = db.scalars(tq(Draft, Draft.action_id.in_(action_ids))).all() if action_ids else []
    trail = db.scalars(
        tq(
            AuditLog,
            or_(
                (AuditLog.entity == "deal") & (AuditLog.entity_id == str(d.id)),
                (AuditLog.entity == "contact") & (AuditLog.entity_id == str(d.contact_id)),
            ),
        ).order_by(AuditLog.id)
    ).all()
    thread = db.scalars(tq(EmailThread, EmailThread.deal_id == d.id)).first()
    return {
        **_deal_row(db, d, contacts),
        "win_prob_inputs": d.win_prob_inputs,
        "expected_close": d.expected_close.isoformat() if d.expected_close else None,
        "thread": {
            "thread_id": thread.thread_id if thread else d.thread_ref,
            "subject": thread.subject if thread else None,
            "messages": [
                {
                    "message_id": m.message_id,
                    "sender": m.sender,
                    "sent_at": m.sent_at.isoformat(),
                    "direction": m.direction,
                    "automated": m.automated,
                    "body": m.body,
                    "evidence_quotes": quotes.get(m.message_id, []),
                }
                for m in msgs
            ],
        },
        "stage_history": [
            {
                "id": s.id,
                "from_stage": s.from_stage,
                "to_stage": s.to_stage,
                "confidence": s.confidence,
                "ambiguous": s.ambiguous,
                "method": s.method,
                "status": s.status,
                "reason": s.reason,
                "evidence": s.evidence_json,
                "at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in changes
        ],
        "drafts": [
            {
                "id": x.id,
                "action_id": x.action_id,
                "voice": x.voice,
                "subject": x.subject,
                "body": x.body,
                "folder": x.folder,
                "grounding_ok": x.grounding_ok,
                "is_template": x.is_template,
                "cited_message_ids": x.cited_message_ids,
            }
            for x in drafts
        ],
        "enrolments": _enrol_list(db, d.contact_id),
        "actions": [action_dict(db, a, with_draft=False) for a in actions],
        "audit_trail": [_audit_dict(r) for r in trail],
    }


def get_pipeline(db: Session, deal_type: str | None = None, tier: int | None = None) -> dict:
    """Deals by stage x deal type (`matrix`), plus the board (`board`: deals per stage)."""
    deals = list_deals(db, deal_type=deal_type, tier=tier)
    matrix: dict[str, dict[str, int]] = {s: {} for s in STAGES}
    board: dict[str, list[dict]] = {s: [] for s in STAGES}
    for d in deals:
        matrix.setdefault(d["stage"], {})
        key = d["deal_type"] or "unknown"
        matrix[d["stage"]][key] = matrix[d["stage"]].get(key, 0) + 1
        board.setdefault(d["stage"], []).append(d)
    return {
        "stages": STAGES,
        "matrix": matrix,
        "counts": {s: len(board.get(s, [])) for s in STAGES},
        "board": board,
        "total": len(deals),
    }


def pipeline_changes(db: Session, since: datetime | date | str | None = None) -> list[dict]:
    if since is None:
        since = utcnow() - timedelta(days=7)
    elif isinstance(since, str):
        since = datetime.fromisoformat(since)
    elif not isinstance(since, datetime):
        since = datetime.combine(since, datetime.min.time())
    contacts = {c.id: c for c in db.scalars(tq(Contact))}
    deals = {d.id: d for d in db.scalars(tq(Deal))}
    out = []
    for s in db.scalars(tq(StageChange, StageChange.created_at >= since).order_by(StageChange.id)):
        d = deals.get(s.deal_id)
        c = contacts.get(d.contact_id) if d else None
        out.append(
            {
                "deal_id": s.deal_id,
                "contact": c.email_norm if c else None,
                "contact_name": f"{c.first_name} {c.last_name}".strip() if c else None,
                "from_stage": s.from_stage,
                "to_stage": s.to_stage,
                "confidence": s.confidence,
                "ambiguous": bool(s.ambiguous),
                "evidence": s.evidence_json or [],
                "status": s.status,
                "reason": s.reason,
                "at": s.created_at.isoformat() if s.created_at else None,
            }
        )
    return out


# ---------------------------------------------------------------- dashboard, senders, audit
def get_dashboard(db: Session, filters: dict | None = None, *, refresh: bool = False) -> dict:
    return _dashboard.get_dashboard(db, filters, refresh=refresh)


def sender_health(db: Session) -> dict:
    out = _domain.sender_health(db)
    db.commit()
    return out


def _audit_dict(r: AuditLog) -> dict:
    return {
        "id": r.id,
        "actor": r.actor,
        "entity": r.entity,
        "entity_id": r.entity_id,
        "event": r.event,
        "detail": r.detail_json,
        "at": r.created_at.isoformat() if r.created_at else None,
    }


def audit(db: Session, q: str | None = None, limit: int = 200) -> list[dict]:
    stmt = tq(AuditLog).order_by(AuditLog.id.desc())
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                AuditLog.actor.ilike(like),
                AuditLog.entity.ilike(like),
                AuditLog.event.ilike(like),
                AuditLog.entity_id.ilike(like),
                cast(AuditLog.detail_json, String).ilike(like),
            )
        )
    return [_audit_dict(r) for r in db.scalars(stmt.limit(limit))]


def testdata_zip() -> tuple[bytes, str]:
    """The synthetic test data the app runs on, zipped for a client or user. No ground truth."""
    import io
    import zipfile

    root = default_dataset_dir()
    if not root.is_dir():
        raise NotFound(f"test data folder {root} not found; run `make data-ext`")
    skip = {"truth", "truth_external", "id_map.json"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "README.txt",
            "CellarisBio POC test data. SYNTHETIC: every organisation, person and domain is fictional.\n"
            "fixtures/ = platform exports (Apollo, Instantly, SES, Zoom, conference, chatbot, senders)\n"
            "threads/ = Outlook conversations, images/ = cards and posters, kb/ = approved knowledge,\n"
            "voice/ = writing samples. Ground truth is not included.\n",
        )
        for f in sorted(root.rglob("*")):
            rel = f.relative_to(root)
            if f.is_file() and not (set(rel.parts) & skip):
                z.write(f, f"cellarisbio_test_data/{rel.as_posix()}")
    return buf.getvalue(), "cellarisbio_test_data.zip"


def review_settings(db: Session) -> dict:
    """Whether Tier 1 / Tier 2 enrolments wait in the approval queue (config/tiers.yaml + tenant override)."""
    from app import config_store

    cfg = config_store.get("tiers", db)
    return {k: bool(cfg.get(k, True)) for k in ("tier1_review", "tier2_review")}


def set_review_settings(db: Session, tier2_review: bool, actor: str = "user") -> dict:
    """The queue's Tier 2 review toggle: stored as tenant config, applied from the next cycle."""
    from app.models import TenantConfig

    row = db.scalars(tq(TenantConfig, TenantConfig.name == "tiers")).all()
    row = next((r for r in row if (r.value_json or {}).get("_source") == "review_toggle"), None)
    if row is None:
        row = add(db, TenantConfig(name="tiers", value_json={}))
    row.value_json = {"_source": "review_toggle", "tier2_review": bool(tier2_review)}
    _audit.log(db, actor, "config", "tiers", "review_toggled", {"tier2_review": bool(tier2_review)})
    db.commit()
    return review_settings(db)


def workflow_status(db: Session) -> dict[str, dict]:
    """Last cycle and last run of each workflow (from the audit log), so the page survives a reload."""
    out: dict[str, dict] = {}
    rows = db.scalars(
        tq(AuditLog, AuditLog.event.in_(("cycle", "workflow_run"))).order_by(AuditLog.id.desc()).limit(500)
    ).all()
    for r in rows:
        key = "cycle" if r.event == "cycle" else str(r.entity_id)
        if key in out:
            continue
        d = r.detail_json or {}
        created = d.get("actions_proposed") if key == "cycle" else d.get("created")
        out[key] = {
            "name": key,
            "status": "ok",
            "ran_at": r.created_at.isoformat() if r.created_at else None,
            "actions_created": created,
            "counts": d,
        }
    return out


def audit_log_entry(
    db: Session, actor: str, entity: str, entity_id: Any, event: str, detail: dict | None = None
) -> None:
    """Write one audit row and commit (used by the MCP server)."""
    _audit.log(db, actor, entity, entity_id, event, detail)
    db.commit()


# ---------------------------------------------------------------- chat, conference
def chat(db: Session, session_id: int | None, text: str) -> dict:
    reply = _dep("chatbot").answer(db, session_id, text)
    db.commit()
    return {
        "text": reply.text,
        "sources": list(reply.sources),
        "in_scope": reply.in_scope,
        "escalated": reply.escalated,
        "lead": reply.lead,
        "session_id": reply.session_id,
    }


def _vision_available() -> bool:
    from app import llm

    fn = getattr(llm, "available", None)
    if callable(fn):
        return bool(fn())
    return bool(getattr(llm.settings, "openai_api_key", ""))


def upload_conference(db: Session, filename: str, data: bytes) -> dict:
    from app.storage import get_storage

    safe = Path(filename).name or "upload.bin"
    ref = get_storage().save(f"conference/{safe}", data)
    _audit.log(db, "user", "conference_upload", safe, "conference_upload", {"ref": ref, "bytes": len(data)})
    if not _vision_available():
        db.commit()
        message = (
            "Reading badges and business cards needs a vision LLM, which is not configured here "
            "(set OPENAI_API_KEY). The image was stored and nothing was extracted or invented. "
            "The conference list import (W4) works without it."
        )
        return {
            "ok": False,
            "filename": safe,
            "stored_ref": ref,
            "needs_vision_llm": True,
            "message": message,
            "error": {"code": "needs_vision_llm", "message": message},
        }
    conference = _dep("conference")
    try:
        extracted = conference.extract_from_image(db, data, ref)
    except Exception as exc:
        db.commit()
        message = f"The image could not be read: {exc}"
        return {
            "ok": False,
            "filename": safe,
            "stored_ref": ref,
            "message": message,
            "error": {"code": "extraction_failed", "message": message},
        }
    matched = conference.match_contact(db, extracted)
    lead = add(
        db,
        ConferenceLead(
            image_ref=ref,
            extracted_json=extracted,
            matched_contact_id=matched,
            field_confidence_json=extracted.get("confidence", {}) if isinstance(extracted, dict) else {},
        ),
    )
    db.commit()
    followup = None
    if lead.extracted_json and lead.extracted_json.get("email"):
        try:  # W4 picks the new lead up: reactivation draft (Tier 3) or conference enrolment
            followup = run_workflow(db, "W4", None, {"uploads_only": True}, actor="user")["by_type"]
        except Exception as exc:  # noqa: BLE001 - the upload itself succeeded
            followup = {"error": str(exc)}
    return {
        "ok": True,
        "filename": safe,
        "stored_ref": ref,
        "lead_id": lead.id,
        "extracted": extracted,
        "matched_contact_id": matched,
        "actions": followup,
    }
