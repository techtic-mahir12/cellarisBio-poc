"""W4 conference intake: vision extraction (needs an LLM), CSV rows and contact matching.

Nothing here creates contacts; the W4 workflow (B3b) decides what happens with a lead.
"""

from __future__ import annotations

from email_validator import EmailNotValidError, validate_email
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from app.engine.retrieval import load_cfg, norm_email
from app.models import ConferenceLead, Contact, Organization
from app.tenancy import add, tq


def _check_email(email: str | None) -> bool:
    if not email:
        return False
    try:
        validate_email(email, check_deliverability=False)
        return True
    except EmailNotValidError:
        return False


def extract_from_image(db: Session, image_bytes: bytes, ref: str) -> dict:
    """Vision LLM -> strict JSON with per-field confidence. Raises LLMNotConfiguredError offline (no fake)."""
    from app import llm

    if not llm.available():
        raise llm.LLMNotConfiguredError("Image extraction needs a vision LLM (set OPENAI_API_KEY).")
    cfg = load_cfg("conference")
    fields = cfg.get("fields", ["name", "affiliation", "email", "research_topic"])
    out = llm.call_json(
        "conference_extract",
        system=cfg["vision"]["system"],
        prompt="Extract the lead's details from this image.",
        schema_hint=cfg["vision"]["schema_hint"],
        db=db,
        images=[image_bytes],
    )
    conf_in = out.get("confidence") or {}
    values = {f: (out.get(f) or None) for f in fields}
    conf = {f: max(0.0, min(1.0, float(conf_in.get(f, 0.0) or 0.0))) for f in fields}
    if values.get("email") and not _check_email(values["email"]):
        conf["email"] = 0.0  # a malformed address is never trusted, whatever the model said
    lead = add(db, ConferenceLead(image_ref=ref, extracted_json=values, field_confidence_json=conf))
    lead.matched_contact_id = match_contact(db, values)
    db.flush()
    return {**values, "confidence": conf, "lead_id": lead.id, "matched_contact_id": lead.matched_contact_id}


def rows_to_leads(db: Session, rows: list[dict]) -> list[ConferenceLead]:
    """CSV rows `{row_id, name, email, affiliation, research_topic, kind}` -> ConferenceLead (idempotent)."""
    leads = []
    for row in rows:
        ref = f"csv:{row['row_id']}"
        values = {
            "name": row.get("name") or None,
            "affiliation": row.get("affiliation") or None,
            "email": row.get("email") or None,
            "research_topic": row.get("research_topic") or None,
            "row_id": row["row_id"],
            "kind": row.get("kind"),
            "email_valid": _check_email(row.get("email")),
        }
        conf = {f: 1.0 for f in ("name", "affiliation", "email", "research_topic")}
        if not values["email_valid"]:
            conf["email"] = 0.0
        lead = db.scalars(tq(ConferenceLead, ConferenceLead.image_ref == ref)).first()
        if lead is None:
            lead = add(db, ConferenceLead(image_ref=ref))
        lead.extracted_json, lead.field_confidence_json = values, conf
        lead.matched_contact_id = match_contact(db, values)
        leads.append(lead)
    db.flush()
    return leads


def match_contact(db: Session, extracted: dict) -> int | None:
    """Normalised email first, then fuzzy name (ratio >= cfg) at the same organisation domain."""
    cfg = load_cfg("conference").get("match", {})
    name_min = float(cfg.get("name_ratio", 92))
    aff_min = float(cfg.get("affiliation_ratio", 90))
    email = extracted.get("email")
    if email and _check_email(email):
        norm = norm_email(email)
        hit = db.scalars(tq(Contact, Contact.email_norm == norm, Contact.status != "merged")).first()
        if hit is not None:
            return hit.id
    name = (extracted.get("name") or "").strip().lower()
    if not name:
        return None
    domain = norm_email(email).rsplit("@", 1)[-1] if _check_email(email) else None
    affiliation = (extracted.get("affiliation") or "").strip().lower()
    best: tuple[float, int] | None = None
    q = tq(Contact, Contact.status != "merged")
    for c in db.scalars(q):
        full = f"{c.first_name} {c.last_name}".strip().lower()
        ratio = fuzz.ratio(name, full)
        if not full or ratio < name_min:
            continue
        org = db.get(Organization, c.org_id) if c.org_id else None
        if org is None:
            continue
        if domain:
            same_org = org.domain.lower() == domain
        else:
            same_org = bool(affiliation) and fuzz.token_set_ratio(affiliation, org.name.lower()) >= aff_min
        if same_org and (best is None or ratio > best[0]):
            best = (ratio, c.id)
    return best[1] if best else None
