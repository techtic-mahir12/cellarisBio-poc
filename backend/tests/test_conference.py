"""W4 conference intake tests (SYNTHETIC rows)."""
# ruff: noqa: E501

import pytest

from app.engine import conference
from app.models import ConferenceLead, Contact, Organization
from app.tenancy import add


@pytest.fixture()
def people(db):
    org = add(db, Organization(name="Acme Biosciences", domain="acme-bio.org"))
    db.flush()
    c = add(db, Contact(email_norm="maria.lopez@acme-bio.org", first_name="Maria", last_name="Lopez", org_id=org.id))
    other = add(db, Contact(email_norm="x@elsewhere.com", first_name="Maria", last_name="Lopez",
                            org_id=add(db, Organization(name="Elsewhere", domain="elsewhere.com")).id))
    db.flush()
    return c, other


ROWS = [
    {"row_id": "r1", "name": "Maria Lopez", "email": "MARIA.LOPEZ+conf@acme-bio.org",
     "affiliation": "Acme Biosciences", "research_topic": "T cells", "kind": "card"},
    {"row_id": "r2", "name": "maria lopez", "email": "ml@acme-bio.org", "affiliation": "Acme", "research_topic": "", "kind": "poster"},
    {"row_id": "r3", "name": "New Person", "email": "not-an-email", "affiliation": "Nowhere", "research_topic": "x", "kind": "card"},
]


def test_rows_to_leads_and_match(db, people):
    c, _ = people
    leads = conference.rows_to_leads(db, ROWS)
    assert [lead.matched_contact_id for lead in leads] == [c.id, c.id, None]
    assert leads[0].field_confidence_json == {"name": 1.0, "affiliation": 1.0, "email": 1.0, "research_topic": 1.0}
    assert leads[2].extracted_json["email_valid"] is False and leads[2].field_confidence_json["email"] == 0.0
    conference.rows_to_leads(db, ROWS)  # idempotent
    assert len(db.query(ConferenceLead).all()) == 3
    assert len(db.query(Contact).all()) == 2  # matching never creates contacts


def test_match_requires_same_org_domain(db, people):
    assert conference.match_contact(db, {"name": "Maria Lopez", "email": "m@other.org"}) is None
    assert conference.match_contact(db, {"name": "Maria Lopez", "affiliation": "Acme Biosciences"}) == people[0].id
    assert conference.match_contact(db, {"name": "", "email": None}) is None


def test_image_extraction_raises_offline(db, monkeypatch):
    from app import llm

    monkeypatch.setattr(llm, "available", lambda: False, raising=False)
    with pytest.raises(llm.LLMNotConfiguredError):
        conference.extract_from_image(db, b"png", "images/card_01.png")


def test_image_extraction_with_stub_llm(db, people, monkeypatch):
    from app import llm

    seen = {}

    def fake(purpose, system, prompt, schema_hint, db=None, images=None):
        seen["images"] = images
        return {"name": "Maria Lopez", "affiliation": "Acme Biosciences", "email": "bad@@x",
                "research_topic": None, "confidence": {"name": 0.9, "affiliation": 0.8, "email": 0.9}}

    monkeypatch.setattr(llm, "available", lambda: True, raising=False)
    monkeypatch.setattr(llm, "call_json", fake, raising=False)
    out = conference.extract_from_image(db, b"png", "images/card_01.png")
    assert seen["images"] == [b"png"]
    assert out["confidence"]["email"] == 0.0 and out["confidence"]["research_topic"] == 0.0
    assert out["matched_contact_id"] == people[0].id  # invalid email ignored; name + affiliation match
    assert db.query(ConferenceLead).count() == 1
