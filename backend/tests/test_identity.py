"""M1 identity: one test per dedupe rule D1-D6, plus idempotency. SYNTHETIC fixtures."""

from datetime import datetime

from app.clock import utcnow
from app.engine.identity import normalise_email, resolve
from app.engine.types import RawRecord
from app.models import AuditLog, Contact, ContactSource, MergeLog, Organization
from app.tenancy import tq

ALIASES = {"alias-bio.example": "bio.example"}


def rec(
    ext,
    email,
    first="Ana",
    last="Ruiz",
    org="Bio Org",
    dom="bio.example",
    platform="apollo",
    title=None,
    **raw,
):
    return RawRecord(
        platform=platform,
        external_id=ext,
        email=email,
        first_name=first,
        last_name=last,
        title=title,
        org_name=org,
        org_domain=dom,
        raw=raw,
    )


def contacts(db):
    return list(db.scalars(tq(Contact)))


def test_normalise_email():
    assert normalise_email(" Ana.Ruiz+news@Alias-Bio.example ", ALIASES) == "ana.ruiz@bio.example"


def test_d1_same_normalised_email(db):
    res = resolve(
        db, [rec("a1", "ana@bio.example"), rec("i1", "ANA@bio.example", platform="instantly")], ALIASES
    )
    assert len(contacts(db)) == 1 and res.merges == 1
    log = db.scalars(tq(MergeLog)).one()
    assert log.rule_id == "D1" and log.decided_by == "system"
    assert res.contact_by_source[("apollo", "a1")] == res.contact_by_source[("instantly", "i1")]
    assert len(list(db.scalars(tq(ContactSource)))) == 2  # source attribution kept


def test_d2_plus_tag_and_alias_domain(db):
    res = resolve(
        db,
        [
            rec("a1", "ana@bio.example"),
            rec("s1", "ana+promo@bio.example", platform="ses"),
            rec("s2", "ana@alias-bio.example", platform="zoom"),
        ],
        ALIASES,
    )
    assert len(contacts(db)) == 1 and res.merges == 2
    assert {m.rule_id for m in db.scalars(tq(MergeLog))} == {"D2"}


def test_d3_fuzzy_name_same_org(db):
    res = resolve(
        db,
        [
            rec("a1", "ana.ruiz@bio.example", first="Ana", last="Ruiz"),
            rec("i1", "aruiz@alias-bio.example", first="Anna", last="Ruiz", platform="instantly"),
        ],
        ALIASES,
    )
    assert len(contacts(db)) == 1 and res.merges == 1
    log = db.scalars(tq(MergeLog)).one()
    assert log.rule_id == "D3" and log.score >= 0.92


def test_d3_low_similarity_not_merged(db):
    resolve(
        db,
        [
            rec("a1", "ana@bio.example", first="Ana", last="Ruiz"),
            rec("a2", "bob@bio.example", first="Bob", last="Stone"),
        ],
        ALIASES,
    )
    assert len(contacts(db)) == 2 and not list(db.scalars(tq(MergeLog)))


def test_d4_job_change_never_merged_pending_review(db):
    res = resolve(
        db,
        [
            rec("a1", "ana@bio.example", org="Bio Org", dom="bio.example", research_focus="organoids"),
            rec("a2", "ana@other.example", org="Other Inc", dom="other.example", research_focus="organoids"),
        ],
        ALIASES,
    )
    assert len(contacts(db)) == 2 and res.review_pairs == 1 and res.merges == 0
    log = db.scalars(tq(MergeLog)).one()
    assert log.rule_id == "D4" and log.decided_by == "pending_review"
    assert res.contact_by_source[("apollo", "a1")] != res.contact_by_source[("apollo", "a2")]


def test_d5_same_name_other_org_other_focus_separate(db):
    res = resolve(
        db,
        [
            rec("a1", "ana@bio.example", research_focus="organoids", title="Scientist"),
            rec(
                "a2",
                "ana@other.example",
                org="Other Inc",
                dom="other.example",
                research_focus="plant genetics",
                title="Professor",
            ),
        ],
        ALIASES,
    )
    assert len(contacts(db)) == 2 and res.review_pairs == 0 and not list(db.scalars(tq(MergeLog)))
    assert any(a.event == "separate" for a in db.scalars(tq(AuditLog)))


def test_d6_newest_field_wins_and_both_logged(db):
    old = rec("a1", "ana@bio.example", title="Postdoc", updated_at="2025-01-01T10:00:00")
    new = rec(
        "i1",
        "ana@bio.example",
        title="Senior Scientist",
        platform="instantly",
        updated_at="2025-06-01T10:00:00",
    )
    resolve(db, [new, old], ALIASES)  # order in the list does not matter, timestamps do
    c = contacts(db)[0]
    assert c.title == "Senior Scientist" and c.seniority == "senior"
    conflict = [a for a in db.scalars(tq(AuditLog)) if a.event == "field_conflict"]
    assert len(conflict) == 1
    d = conflict[0].detail_json
    assert d["rule"] == "D6" and {d["old"], d["new"]} == {"Postdoc", "Senior Scientist"}
    assert d["kept"] == "Senior Scientist"


def test_idempotent_rerun_and_new_records_match_existing(db):
    base = [rec("a1", "ana@bio.example"), rec("i1", "ana@bio.example", platform="instantly")]
    resolve(db, base, ALIASES)
    n_sources = len(list(db.scalars(tq(ContactSource))))
    again = resolve(db, base, ALIASES)
    assert len(contacts(db)) == 1 and len(list(db.scalars(tq(ContactSource)))) == n_sources
    assert again.merges == 0 and len(again.contact_by_source) == 2
    later = resolve(db, [rec("z1", "ana+x@bio.example", platform="zoom")], ALIASES)
    assert len(contacts(db)) == 1 and later.merges == 1


def test_organization_and_seniority(db):
    resolve(db, [rec("a1", "ana@bio.example", title="Director of R&D")], ALIASES)
    assert db.scalars(tq(Organization)).one().domain == "bio.example"
    assert contacts(db)[0].seniority == "director"
    raw = db.scalars(tq(ContactSource)).one().raw_json
    assert raw["email"] == "ana@bio.example" and raw["platform"] == "apollo"
    assert isinstance(utcnow(), datetime)
