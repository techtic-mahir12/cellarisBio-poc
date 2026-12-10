"""M1 suppression U1-U5. By normalised email, global; enrolments are stopped (paused), never deleted."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.engine.identity import normalise_email
from app.engine.types import RawEvent, RawRecord
from app.models import AuditLog, Contact, Enrollment, Suppression
from app.tenancy import add, tq

HARD_BOUNCE = {"permanent", "hard", "undetermined_hard"}


def is_suppressed(db: Session, email_norm: str) -> bool:
    return db.scalars(tq(Suppression, Suppression.email_norm == email_norm).limit(1)).first() is not None


def _audit(db: Session, actor: str, contact_id: int | None, event: str, detail: dict) -> None:
    add(
        db,
        AuditLog(
            actor=actor,
            entity="contact",
            entity_id=str(contact_id) if contact_id else None,
            event=event,
            detail_json=detail,
        ),
    )


def stop_enrolments(db: Session, contact_id: int, reason: str = "suppressed", actor: str = "system") -> int:
    """Pause (not delete) every active enrolment of a contact. Returns how many were stopped."""
    rows = list(
        db.scalars(tq(Enrollment, Enrollment.contact_id == contact_id, Enrollment.status == "active"))
    )
    for e in rows:
        e.status = "paused"
        e.paused_reason = reason
        _audit(
            db,
            actor,
            contact_id,
            "enrolment_paused",
            {"enrollment_id": e.id, "platform": e.platform, "reason": reason},
        )
    return len(rows)


def _mark_contacts(db: Session, email_norm: str, actor: str) -> None:
    for c in db.scalars(tq(Contact, Contact.email_norm == email_norm)):
        c.status = "suppressed"
        stop_enrolments(db, c.id, "suppressed", actor)


def suppress(
    db: Session, email_norm: str, reason: str, source_platform: str | None = None, actor: str = "system"
) -> Suppression:
    """U1-U4: one Suppression row per email (first reason kept), contacts flagged, enrolments paused."""
    email_norm = normalise_email(email_norm)
    row = db.scalars(tq(Suppression, Suppression.email_norm == email_norm).limit(1)).first()
    if row is None:
        row = add(db, Suppression(email_norm=email_norm, reason=reason, source_platform=source_platform))
        db.flush()
        _audit(
            db,
            actor,
            None,
            "suppressed",
            {"email_norm": email_norm, "reason": reason, "source_platform": source_platform},
        )
        if reason == "complaint":
            _audit(
                db,
                actor,
                None,
                "sender_health_warning",
                {"email_norm": email_norm, "platform": source_platform, "rule": "U3"},
            )
    _mark_contacts(db, email_norm, actor)
    return row


def _bounce_is_hard(ev: RawEvent) -> bool:
    kind = ev.payload.get("bounce_type") or ev.payload.get("bounceType") or ev.payload.get("type")
    return kind is None or str(kind).lower() in HARD_BOUNCE


def apply(
    db: Session,
    records: list[RawRecord],
    events: list[RawEvent],
    contact_by_source: dict[tuple[str, str], int],
) -> int:
    """U1 opt-outs, U2 hard bounces, U3 complaints, U5 later imports of suppressed emails.

    Returns the number of contacts newly set to `suppressed`. Idempotent.
    """
    before = {c.id for c in db.scalars(tq(Contact, Contact.status == "suppressed"))}
    rec_by_ref = {(r.platform, str(r.external_id)): r for r in records}

    def contact_email(cid: int) -> str | None:
        c = db.get(Contact, cid)
        return c.email_norm if c else None

    for r in records:  # U1 (opt-out flag on a platform record)
        cid = contact_by_source.get((r.platform, str(r.external_id)))
        if r.unsubscribed and cid:
            _suppress_pair(db, r, cid, "opt_out", contact_email)
    for ev in events:
        reason = {"unsubscribe": "opt_out", "complaint": "complaint", "bounce": "bounce"}.get(ev.type)
        if reason is None or (reason == "bounce" and not _bounce_is_hard(ev)):
            continue
        ref = (ev.platform, str(ev.record_external_id))
        cid = contact_by_source.get(ref)
        rec = rec_by_ref.get(ref)
        if cid and rec:
            _suppress_pair(db, rec, cid, reason, contact_email)
        elif cid:
            email = contact_email(cid)
            if email:
                suppress(db, email, reason, ev.platform)
    # U5: a record imported later for an already-suppressed email becomes a suppressed contact
    for r in records:
        cid = contact_by_source.get((r.platform, str(r.external_id)))
        if not cid:
            continue
        c = db.get(Contact, cid)
        if c and c.status != "suppressed":
            emails = {normalise_email(r.email), c.email_norm}
            hit = next((e for e in emails if e and is_suppressed(db, e)), None)
            if hit:
                suppress(
                    db, c.email_norm, "opt_out", r.platform
                )  # row exists; flags contact + stops enrolments
                _audit(
                    db,
                    "system",
                    c.id,
                    "suppressed_on_import",
                    {"rule": "U5", "email_norm": hit, "platform": r.platform},
                )
    db.flush()
    after = {c.id for c in db.scalars(tq(Contact, Contact.status == "suppressed"))}
    return len(after - before)


def _suppress_pair(db: Session, r: RawRecord, cid: int, reason: str, contact_email) -> None:
    """Suppress the record's own address and the matched contact's address."""
    for email in {normalise_email(r.email), contact_email(cid)}:
        if email:
            suppress(db, email, reason, r.platform)
    c = db.get(Contact, cid)
    if c and c.status != "suppressed":
        c.status = "suppressed"
        stop_enrolments(db, cid)
