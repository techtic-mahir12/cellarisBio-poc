"""Safety guards G1-G5 (spec M4). One entry point: `guard_check(db, action)`; it never raises.

Order of checks: G1, G2, G4, G3, G5 (first failing guard wins).
- G1 contact is suppressed: every action blocked, except stopping outreach (`pause`).
- G2 Tier 3 contact or sender `elmar` (or an Elmar domain): `send` and automated `enrol` blocked; a
  `draft` is allowed only into `outlook_drafts`; tasks are always allowed.
- G4 `send`/`enrol` blocked while the contact has a paused enrolment or after a substantive inbound reply
  (a non-automated inbound message on a deal at Qualify or later).
- G3 a second active enrolment for a contact: `enrol` blocked.
- G5 `send`/`enrol` from a sender whose health_status is "unhealthy" blocked.
Stopping outreach (`pause`, `pause_enrolment`) is never blocked by any guard.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app import audit, config_store
from app.models import Contact, Deal, EmailMessage, Enrollment, Sender, Suppression
from app.tenancy import tq

logger = logging.getLogger(__name__)

OUTBOUND_AUTOMATED = ("send", "enrol")


@dataclass
class GuardResult:
    allowed: bool
    guard: str | None
    reason: str


def _allow(reason: str = "ok") -> GuardResult:
    return GuardResult(True, None, reason)


def _contact(db: Session, contact_id: Any) -> Contact | None:
    if contact_id is None:
        return None
    return db.scalars(tq(Contact, Contact.id == contact_id)).first()


def _is_suppressed(db: Session, contact: Contact) -> bool:
    if contact.status == "suppressed":
        return True
    return db.scalars(tq(Suppression, Suppression.email_norm == contact.email_norm)).first() is not None


def _has_substantive_reply(db: Session, contact_id: int, stages: list[str]) -> bool:
    deals = db.scalars(tq(Deal, Deal.contact_id == contact_id, Deal.stage.in_(stages))).all()
    for deal in deals:
        hit = db.scalars(
            tq(
                EmailMessage,
                EmailMessage.deal_id == deal.id,
                EmailMessage.direction == "inbound",
                EmailMessage.automated.is_(False),
            )
        ).first()
        if hit is not None:
            return True
    return False


def _enrollments(db: Session, contact_id: int, status: str) -> int:
    return len(
        db.scalars(tq(Enrollment, Enrollment.contact_id == contact_id, Enrollment.status == status)).all()
    )


def _evaluate(db: Session, action: dict, cfg: dict) -> GuardResult:
    atype = action.get("type")
    if atype in cfg.get("always_allowed_types", []):
        return _allow("stopping outreach is never blocked")
    contact = _contact(db, action.get("contact_id"))
    if contact is None:
        return _allow("no contact on record")

    # G1
    if _is_suppressed(db, contact):
        return GuardResult(False, "G1", f"contact {contact.email_norm} is suppressed")

    sender_key = action.get("sender_key")
    tier = action.get("tier") or contact.tier
    sender = db.scalars(tq(Sender, Sender.key == sender_key)).first() if sender_key else None
    elmar_domains = {d.lower() for d in cfg.get("elmar_domains", [])}
    if sender is not None:
        elmar_domains_of_sender = {d.lower() for d in (sender.domains or [])}
    else:
        elmar_domains_of_sender = set()
    is_elmar = sender_key == cfg.get("elmar_sender_key", "elmar") or (
        bool(elmar_domains_of_sender) and elmar_domains_of_sender <= elmar_domains
    )

    # G2
    if atype in OUTBOUND_AUTOMATED:
        if tier == 3 and cfg.get("tier3_draft_only", True):
            return GuardResult(False, "G2", f"Tier 3 contact: automated {atype} not allowed, draft only")
        if is_elmar:
            return GuardResult(False, "G2", f"sender elmar never sends automatically ({atype} blocked)")
    if atype == "draft" and tier == 3 and action.get("folder") != cfg.get("draft_folder", "outlook_drafts"):
        return GuardResult(False, "G2", "Tier 3 drafts must go to outlook_drafts")

    # G4
    if atype in OUTBOUND_AUTOMATED:
        if _enrollments(db, contact.id, "paused"):
            return GuardResult(False, "G4", "contact has a paused enrolment")
        if _has_substantive_reply(db, contact.id, cfg.get("substantive_stages", [])):
            return GuardResult(False, "G4", "substantive inbound reply on an open deal")

    # G3
    if atype == "enrol" and _enrollments(db, contact.id, "active"):
        return GuardResult(False, "G3", "contact already has an active enrolment")

    # G5
    if atype in OUTBOUND_AUTOMATED and sender is not None:
        if sender.health_status == "unhealthy":
            return GuardResult(False, "G5", f"sender {sender.key} is unhealthy")
        domain = str(action.get("domain") or "").lower()
        if domain and domain in {d.lower() for d in (sender.unhealthy_domains or [])}:
            return GuardResult(False, "G5", f"sending domain {domain} of {sender.key} is unhealthy")
    return _allow()


def guard_check(db: Session, action: dict) -> GuardResult:
    """Check one proposed action. Never raises; writes an audit row (event "blocked") only when blocked."""
    try:
        result = _evaluate(db, action, config_store.get("guards", db))
    except Exception as exc:  # fail closed on outbound sends, open on stops
        logger.exception("guard_check failed")
        if action.get("type") in ("pause", "pause_enrolment"):
            return _allow("error while checking; stopping outreach allowed")
        return GuardResult(False, "G1", f"guard error, failing closed: {type(exc).__name__}")
    if not result.allowed:
        try:
            audit.log(
                db,
                "system",
                "contact",
                action.get("contact_id"),
                "blocked",
                {"guard": result.guard, "reason": result.reason, "action": _jsonable(action)},
            )
            db.flush()
        except Exception:
            logger.exception("could not write blocked audit row")
    return result


def _jsonable(action: dict) -> dict:
    return {
        k: (v if isinstance(v, (str, int, float, bool, type(None), list, dict)) else str(v))
        for k, v in action.items()
    }


def record_block(db: Session, action_row: Any, result: GuardResult) -> None:
    """Mark an Action row as blocked by the guard result (adds no commit)."""
    action_row.status = "blocked"
    action_row.blocked_guard = result.guard
    if not action_row.reason:
        action_row.reason = result.reason
