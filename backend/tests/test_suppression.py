"""M1 suppression: one test per rule U1-U5. SYNTHETIC fixtures."""

from datetime import datetime

from app.engine.identity import resolve
from app.engine.suppression import apply, is_suppressed, suppress
from app.engine.types import RawEvent, RawRecord
from app.models import AuditLog, Contact, Enrollment, Suppression
from app.tenancy import add, tq

T0 = datetime(2026, 1, 10, 9, 0, 0)


def rec(ext, email, platform="apollo", unsub=False):
    return RawRecord(
        platform=platform,
        external_id=ext,
        email=email,
        first_name="Ana",
        last_name="Ruiz",
        org_name="Bio",
        org_domain="bio.example",
        unsubscribed=unsub,
    )


def ev(eid, etype, ext="a1", platform="apollo", **payload):
    return RawEvent(
        external_id=eid, platform=platform, record_external_id=ext, type=etype, ts=T0, payload=payload
    )


def setup(db, records, with_enrolment=True):
    res = resolve(db, records, {})
    if with_enrolment:
        for cid in set(res.contact_by_source.values()):
            add(db, Enrollment(contact_id=cid, platform="apollo", external_ref="seq1", status="active"))
    db.flush()
    return res


def contact(db, email="ana@bio.example"):
    return db.scalars(tq(Contact, Contact.email_norm == email)).one()


def test_u1_optout_suppresses_and_stops_enrolments(db):
    records = [rec("a1", "ana@bio.example", unsub=True)]
    res = setup(db, records)
    n = apply(db, records, [], res.contact_by_source)
    assert n == 1 and contact(db).status == "suppressed" and is_suppressed(db, "ana@bio.example")
    enr = db.scalars(tq(Enrollment)).one()  # stopped, not deleted
    assert enr.status == "paused" and enr.paused_reason == "suppressed"
    assert db.scalars(tq(Suppression)).one().reason == "opt_out"
    assert any(a.event == "enrolment_paused" for a in db.scalars(tq(AuditLog)))


def test_u1_unsubscribe_event(db):
    records = [rec("a1", "ana@bio.example")]
    res = setup(db, records, with_enrolment=False)
    apply(db, records, [ev("e1", "unsubscribe")], res.contact_by_source)
    assert contact(db).status == "suppressed"


def test_u2_hard_bounce_only(db):
    records = [rec("a1", "ana@bio.example"), rec("a2", "bob@bio.example")]
    records[1].first_name = "Bob"
    records[1].last_name = "Stone"
    res = setup(db, records, with_enrolment=False)
    apply(
        db,
        records,
        [
            ev("e1", "bounce", ext="a1", bounce_type="Permanent"),
            ev("e2", "bounce", ext="a2", bounce_type="Transient"),
        ],
        res.contact_by_source,
    )
    assert contact(db).status == "suppressed"
    assert contact(db, "bob@bio.example").status == "active"
    assert db.scalars(tq(Suppression)).one().reason == "bounce"


def test_u3_complaint_with_sender_health_warning(db):
    records = [rec("a1", "ana@bio.example", platform="ses")]
    res = setup(db, records, with_enrolment=False)
    apply(db, records, [ev("e1", "complaint", platform="ses")], res.contact_by_source)
    assert contact(db).status == "suppressed"
    assert db.scalars(tq(Suppression)).one().reason == "complaint"
    assert any(a.event == "sender_health_warning" for a in db.scalars(tq(AuditLog)))


def test_u4_manual_suppression(db):
    setup(db, [rec("a1", "ana@bio.example")])
    row = suppress(db, "ana@bio.example", "manual", actor="user")
    assert row.reason == "manual" and contact(db).status == "suppressed"
    assert db.scalars(tq(Enrollment)).one().status == "paused"
    suppress(db, "ana@bio.example", "manual", actor="user")  # idempotent
    assert len(list(db.scalars(tq(Suppression)))) == 1


def test_u5_later_import_created_as_suppressed(db):
    suppress(db, "late@bio.example", "opt_out", "ses")
    records = [rec("c1", "Late+x@bio.example", platform="conference")]
    res = resolve(db, records, {})
    n = apply(db, records, [], res.contact_by_source)
    c = contact(db, "late@bio.example")
    assert n == 1 and c.status == "suppressed"
    assert any(a.event == "suppressed_on_import" for a in db.scalars(tq(AuditLog)))
    assert apply(db, records, [], res.contact_by_source) == 0  # idempotent
