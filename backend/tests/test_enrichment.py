"""Enrichment stand-in: fixed lookup fills empty fields only; idempotent, audited, optional. SYNTHETIC."""

from app import config_store
from app.engine import enrichment
from app.engine.identity import resolve
from app.engine.types import RawRecord
from app.models import AuditLog, Contact
from app.tenancy import tq

TABLE = {
    "ana.ruiz@bio.example": {
        "title": "Principal Investigator",
        "research_focus": "kinase selectivity panels",
        "target_class": "kinase",
    },
    "ben.cole@bio.example": {"title": "Should Not Win", "research_focus": "ion channel screening"},
}


def _contacts(db):
    config_store.clear_cache()
    recs = [
        RawRecord(
            platform="apollo", external_id="a1", email="Ana.Ruiz@bio.example", first_name="Ana",
            last_name="Ruiz", title=None, org_name="Bio Org", org_domain="bio.example", raw={},
        ),
        RawRecord(
            platform="apollo", external_id="a2", email="ben.cole@bio.example", first_name="Ben",
            last_name="Cole", title="Lab Manager", org_name="Bio Org", org_domain="bio.example", raw={},
        ),
    ]
    resolve(db, recs, {})
    db.flush()
    return {c.email_norm: c for c in db.scalars(tq(Contact))}


def test_fills_only_empty_fields_and_never_overwrites(db):
    cs = _contacts(db)
    out = enrichment.apply(db, TABLE)
    assert out["contacts_enriched"] == 2 and "STAND-IN" in out["label"]
    ana, ben = cs["ana.ruiz@bio.example"], cs["ben.cole@bio.example"]
    got = (ana.title, ana.research_focus, ana.target_class)
    assert got == ("Principal Investigator", "kinase selectivity panels", "kinase")
    assert ana.seniority  # derived from the filled title
    assert ben.title == "Lab Manager"  # the platform value is kept
    assert ben.research_focus == "ion channel screening"


def test_idempotent_and_audited(db):
    _contacts(db)
    enrichment.apply(db, TABLE)
    again = enrichment.apply(db, TABLE)
    assert again["contacts_enriched"] == 0 and again["fields_filled"] == 0
    rows = db.scalars(tq(AuditLog, AuditLog.event == "enriched")).all()
    assert len(rows) == 2 and all("STAND-IN" in r.detail_json["source"] for r in rows)


def test_scope_and_empty_table(db):
    cs = _contacts(db)
    only = {cs["ana.ruiz@bio.example"].id}
    out = enrichment.apply(db, TABLE, only)
    assert out["contacts_checked"] == 1 and out["contacts_enriched"] == 1
    assert enrichment.apply(db, {})["contacts_enriched"] == 0
