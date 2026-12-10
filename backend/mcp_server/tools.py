"""The ten MCP tools. Each one opens a session, calls `app.services` (the same layer as the API, so the
guards apply identically) and writes an `audit_log` row with actor "claude"."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from contextlib import contextmanager
from functools import wraps
from typing import Any

from app import services
from app.db import Base, SessionLocal, engine

ACTOR = "claude"


@contextmanager
def session_scope():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _audited(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Run the tool in its own session and log the call (arguments and outcome) as actor claude."""

    @wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Any:
        with session_scope() as db:
            try:
                out = fn(db, *args, **kwargs)
            except (services.NotFound, services.InvalidTransition) as exc:
                db.rollback()
                services.audit_log_entry(
                    db, ACTOR, "mcp_tool", fn.__name__, "mcp_call", {"args": kwargs, "error": str(exc)}
                )
                return {"error": str(exc)}
            services.audit_log_entry(db, ACTOR, "mcp_tool", fn.__name__, "mcp_call", {"args": kwargs})
            return out

    sig = inspect.signature(fn)
    inner.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:])  # type: ignore[attr-defined]
    inner.__annotations__ = {k: v for k, v in fn.__annotations__.items() if k != "db"}
    return inner


@_audited
def search_contacts(
    db,
    q: str | None = None,
    tier: int | None = None,
    deal_type: str | None = None,
    stage: str | None = None,
    sender: str | None = None,
    webinar_attended: bool | None = None,
    attended_since: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Search contacts. Filters: free text, tier (1-3), deal_type (OTI, MT_REAGENTS, MT_SERVICES), deal stage,
    sender, whether they attended the webinar (optionally since an ISO date)."""
    return services.search_contacts(
        db,
        q=q,
        tier=tier,
        deal_type=deal_type,
        stage=stage,
        sender=sender,
        webinar_attended=webinar_attended,
        attended_since=attended_since,
        limit=limit,
    )


@_audited
def get_pipeline(db, deal_type: str | None = None, tier: int | None = None) -> dict:
    """Deal counts by stage and deal type, plus the deals on each stage."""
    return services.get_pipeline(db, deal_type=deal_type, tier=tier)


@_audited
def get_deal_timeline(db, deal_id: int) -> dict:
    """One deal: thread, evidence quotes, stage history, drafts, enrolments and audit trail."""
    return services.get_deal(db, deal_id)


@_audited
def pipeline_changes(db, since: str | None = None) -> list[dict]:
    """Stage changes since an ISO date/time (default: the last 7 days)."""
    return services.pipeline_changes(db, since)


@_audited
def list_pending_actions(db, workflow: str | None = None, sender: str | None = None) -> list[dict]:
    """Actions waiting for approval (status proposed), optionally by workflow (cycle, W1..W5) or sender."""
    return services.list_actions(db, status="proposed", workflow=workflow, sender=sender)


@_audited
def approve_action(db, action_id: int) -> dict:
    """Approve one proposed action. It runs through the guarded path and ends executed or blocked."""
    return services.approve_action(db, action_id, actor=ACTOR)


@_audited
def reject_action(db, action_id: int, reason: str | None = None) -> dict:
    """Reject one proposed action."""
    return services.reject_action(db, action_id, actor=ACTOR, reason=reason)


@_audited
def run_workflow(db, name: str) -> dict:
    """Run workflow W1..W5 (or apollo_instantly, ses_campaign, zoom_webinar, conference_leads, chatbot)."""
    return services.run_workflow(db, name, actor=ACTOR)


@_audited
def suppress_contact(db, email: str, reason: str = "manual") -> dict:
    """Stop all outreach to an email address: suppress it globally and pause its enrolments."""
    return services.suppress_contact(db, email, reason=reason, actor=ACTOR)


@_audited
def sender_health(db) -> dict:
    """Health of every sending domain (SPF, DKIM, DMARC, MX, mock bounce/complaint rates)."""
    return services.sender_health(db)


TOOLS: dict[str, Callable[..., Any]] = {
    f.__name__: f
    for f in (
        search_contacts,
        get_pipeline,
        get_deal_timeline,
        pipeline_changes,
        list_pending_actions,
        approve_action,
        reject_action,
        run_workflow,
        suppress_contact,
        sender_health,
    )
}
