"""Enrichment stand-in: fill empty contact fields (title, research focus, target class) from a fixed lookup.

Spec "Stub": a fixed lookup table labelled as a stand-in, no live provider. The table is the dataset fixture
`fixtures/enrichment.json` (raw email -> row), carried on `Bundle.enrichment`. Only empty fields are filled,
never overwritten, so the step is idempotent and cannot undo a platform value. Runs after identity, so it can
not change who is merged with whom (D1-D6 look only at what the platforms supplied).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app import audit, config_store
from app.engine.identity import seniority_for
from app.models import Contact, ContactSource
from app.tenancy import tq


def _raw_emails(db: Session, contact: Contact) -> list[str]:
    emails = [contact.email_norm.lower()]
    for src in db.scalars(tq(ContactSource, ContactSource.contact_id == contact.id)).all():
        raw = str((src.raw_json or {}).get("email") or "").strip().lower()
        if raw and raw not in emails:
            emails.append(raw)
    return emails


def apply(
    db: Session, table: dict[str, dict[str, Any]], contact_ids: set[int] | None = None, actor: str = "system"
) -> dict:
    """Fill empty fields from `table` for the given contacts (all active contacts when None)."""
    cfg = config_store.get("enrichment", db)
    fields = list(cfg.get("fields", ["title", "research_focus", "target_class"]))
    overwrite = bool(cfg.get("overwrite", False))
    label = cfg.get("label", "STAND-IN lookup table")
    dedupe_cfg = config_store.get("dedupe", db)
    if not table:
        return {"label": label, "table_rows": 0, "contacts_checked": 0, "contacts_enriched": 0, "fields_filled": 0}
    q = tq(Contact, Contact.status != "merged")
    contacts = db.scalars(q).all()
    checked = enriched = filled = 0
    for c in contacts:
        if contact_ids is not None and c.id not in contact_ids:
            continue
        checked += 1
        row = next((table[e] for e in _raw_emails(db, c) if e in table), None)
        if row is None:
            continue
        changed: dict[str, str] = {}
        for f in fields:
            new = (row.get(f) or "").strip() if isinstance(row.get(f), str) else row.get(f)
            if not new:
                continue
            if overwrite or not getattr(c, f, None):
                if getattr(c, f, None) != new:
                    setattr(c, f, new)
                    changed[f] = new
        if "title" in changed and not c.seniority:
            c.seniority = seniority_for(c.title, dedupe_cfg)
        if changed:
            enriched += 1
            filled += len(changed)
            audit.log(db, actor, "contact", c.id, "enriched", {"source": label, "filled": changed})
    db.flush()
    return {
        "label": label,
        "table_rows": len(table),
        "contacts_checked": checked,
        "contacts_enriched": enriched,
        "fields_filled": filled,
    }
