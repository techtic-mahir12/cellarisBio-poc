"""M1 identity: normalisation, dedupe D1-D6, ContactSource / Organization / MergeLog rows.

Rules (contracts section 3): D1 same normalised email, D2 same after alias normalisation, D3 fuzzy
name >= 0.92 + same org domain, D4 same name / other org / same focus -> never merged (pending review),
D5 same name / other org / other focus -> separate, D6 newest field value wins on a merge and both values
are audit-logged.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.engine.types import RawRecord
from app.models import AuditLog, Contact, ContactSource, MergeLog, Organization
from app.tenancy import add, tq

_CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
_MIN = datetime.min


def load_config(name: str) -> dict:
    """Config through `app.config_store` when it exists, else straight from `config/<name>.yaml`."""
    try:
        from app import config_store

        return config_store.get(name)
    except ImportError:
        with open(_CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}


@dataclass
class IdentityResult:
    contact_by_source: dict[tuple[str, str], int] = field(default_factory=dict)
    merges: int = 0
    review_pairs: int = 0


def normalise_email(email: str, aliases: dict[str, str] | None = None) -> str:
    """Lower-case, strip a `+tag` from the local part, map alias domains."""
    email = (email or "").strip().lower()
    if "@" not in email:
        return email
    local, domain = email.rsplit("@", 1)
    local = local.split("+", 1)[0]
    domain = (aliases or {}).get(domain, domain)
    return f"{local}@{domain}"


def normalise_domain(domain: str | None, aliases: dict[str, str]) -> str:
    d = (domain or "").strip().lower()
    return aliases.get(d, d)


def seniority_for(title: str | None, cfg: dict | None = None) -> str | None:
    if not title:
        return None
    cfg = cfg or load_config("dedupe")
    low = title.lower()
    for keyword, level in cfg.get("title_seniority", []):
        if re.search(r"\b" + re.escape(keyword.lower()) + r"\b", low):
            return level
    return None


def _clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def _name_key(first: str, last: str) -> str:
    return f"{first} {last}".strip().lower()


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", ""))
        except ValueError:
            return None
    return None


def _first_of(raw: dict, keys: list[str]) -> Any:
    for k in keys:
        if raw.get(k):
            return raw[k]
    return None


@dataclass
class _Mem:
    """In-memory view of one contact, for fast matching."""

    id: int
    name_key: str
    domain: str
    focus: str
    title: str
    ts: datetime | None = None


class _Resolver:
    def __init__(self, db: Session, aliases: dict[str, str]):
        self.db = db
        self.cfg = load_config("dedupe")
        self.aliases = {**self.cfg.get("domain_aliases_extra", {}), **aliases}
        self.threshold = float(self.cfg.get("fuzzy_threshold", 0.92))
        self.res = IdentityResult()
        self.contacts: dict[int, Contact] = {}
        self.orgs: dict[str, Organization] = {}
        self.mem: dict[int, _Mem] = {}
        self.by_email: dict[str, int] = {}  # normalised email -> contact id
        self.by_raw_email: dict[str, int] = {}  # lower-cased raw email -> contact id (D1)
        self.by_domain: dict[str, list[int]] = {}
        self.by_initial: dict[str, list[int]] = {}
        self.sources: dict[tuple[str, str], int] = {}
        self._load()

    # ---------------------------------------------------------------- state
    def _load(self) -> None:
        org_by_id = {}
        for org in self.db.scalars(tq(Organization)):
            org_by_id[org.id] = org
            self.orgs.setdefault(org.domain, org)
        for c in self.db.scalars(tq(Contact)):
            if c.status == "merged":
                continue
            self.contacts[c.id] = c
            org = org_by_id.get(c.org_id) if c.org_id else None
            self._index(c, org.domain if org else "")
        latest: dict[int, datetime] = {}
        for s in self.db.scalars(tq(ContactSource)):
            self.sources[(s.platform, s.external_id)] = s.contact_id
            raw_email = _clean((s.raw_json or {}).get("email")).lower()
            if raw_email and s.contact_id in self.contacts:
                self.by_raw_email.setdefault(raw_email, s.contact_id)
            if s.first_seen and (s.contact_id not in latest or s.first_seen > latest[s.contact_id]):
                latest[s.contact_id] = s.first_seen
        for cid, ts in latest.items():
            if cid in self.mem:
                self.mem[cid].ts = ts

    def _index(self, c: Contact, domain: str) -> None:
        m = _Mem(
            c.id,
            _name_key(c.first_name, c.last_name),
            domain,
            (c.research_focus or "").lower(),
            (c.title or "").lower(),
        )
        self.mem[c.id] = m
        if c.email_norm:
            self.by_email.setdefault(c.email_norm, c.id)
        self.by_domain.setdefault(domain, []).append(c.id)
        if m.name_key:
            self.by_initial.setdefault(m.name_key[:1], []).append(c.id)

    def _org(self, name: str | None, domain: str) -> Organization | None:
        if not domain:
            return None
        org = self.orgs.get(domain)
        if org is None:
            org = add(self.db, Organization(name=_clean(name) or domain, domain=domain))
            self.db.flush()
            self.orgs[domain] = org
        elif not org.name and name:
            org.name = _clean(name)
        return org

    def _audit(self, event: str, contact_id: int, detail: dict) -> None:
        add(
            self.db,
            AuditLog(
                actor="system", entity="contact", entity_id=str(contact_id), event=event, detail_json=detail
            ),
        )

    # ---------------------------------------------------------------- matching
    def _same_name(self, a: str, b: str) -> float:
        return fuzz.ratio(a, b) / 100 if a and b else 0.0

    def _focus_same(self, rec_focus: str, rec_title: str, m: _Mem) -> bool:
        if rec_focus and m.focus:
            return fuzz.ratio(rec_focus, m.focus) / 100 >= float(self.cfg.get("d4_focus_threshold", 0.9))
        if not rec_focus and not m.focus and self.cfg.get("d4_title_fallback", True):
            return bool(rec_title and m.title) and (
                fuzz.ratio(rec_title, m.title) / 100 >= float(self.cfg.get("d4_title_threshold", 0.8))
            )
        return False

    def match(self, rec: RawRecord, key1: str, key2: str, name_key: str, domain: str, focus: str, title: str):
        """Returns ("merge", contact_id, rule, score) | ("d4", contact_id, score) | ("d5", None, 0) | None."""
        if key1 in self.by_raw_email:
            return ("merge", self.by_raw_email[key1], "D1", 1.0)
        if key2 and key2 in self.by_email:
            return ("merge", self.by_email[key2], "D2", 1.0)
        if not name_key:
            return None
        best: tuple[float, int] | None = None
        for cid in self.by_domain.get(domain, []) if domain else []:
            score = self._same_name(name_key, self.mem[cid].name_key)
            if score >= self.threshold and (best is None or score > best[0]):
                best = (score, cid)
        if best:
            return ("merge", best[1], "D3", round(best[0], 4))
        d4: tuple[float, int] | None = None
        seen_other = False
        for cid in self.by_initial.get(name_key[:1], []):
            m = self.mem[cid]
            if m.domain == domain:
                continue
            score = self._same_name(name_key, m.name_key)
            if score < self.threshold:
                continue
            seen_other = True
            if self._focus_same(focus, title, m) and (d4 is None or score > d4[0]):
                d4 = (score, cid)
        if d4:
            return ("d4", d4[1], round(d4[0], 4))
        return ("d5", None, 0.0) if seen_other else None

    # ---------------------------------------------------------------- writes
    def _add_source(self, contact_id: int, rec: RawRecord, ts: datetime | None) -> ContactSource:
        src = add(
            self.db,
            ContactSource(
                contact_id=contact_id,
                platform=rec.platform,
                external_id=str(rec.external_id),
                raw_json=asdict(rec),
                first_seen=ts or utcnow(),
            ),
        )
        self.db.flush()
        self.sources[(rec.platform, str(rec.external_id))] = contact_id
        raw_email = _clean(rec.email).lower()
        if raw_email:
            self.by_raw_email.setdefault(raw_email, contact_id)
        return src

    def _new_contact(
        self,
        rec: RawRecord,
        key2: str,
        first: str,
        last: str,
        org: Organization | None,
        focus: str,
        ts: datetime | None,
    ) -> Contact:
        c = add(
            self.db,
            Contact(
                email_norm=key2,
                first_name=first,
                last_name=last,
                title=_clean(rec.title) or None,
                seniority=seniority_for(rec.title, self.cfg),
                org_id=org.id if org else None,
                research_focus=focus or None,
                status="active",
            ),
        )
        self.db.flush()
        self.contacts[c.id] = c
        self._index(c, org.domain if org else "")
        self.mem[c.id].ts = ts
        return c

    def _merge_fields(
        self,
        c: Contact,
        rec: RawRecord,
        first: str,
        last: str,
        org: Organization | None,
        focus: str,
        ts: datetime | None,
    ) -> None:
        """D6: conflicting fields keep the newest by source timestamp; both values go to the audit log."""
        m = self.mem[c.id]
        record_newer = (ts or _MIN) >= (m.ts or _MIN)
        pairs = {
            "first_name": (c.first_name, first),
            "last_name": (c.last_name, last),
            "title": (c.title, _clean(rec.title)),
            "research_focus": (c.research_focus, focus),
            "org_id": (c.org_id, org.id if org else None),
        }
        for fld, (old, new) in pairs.items():
            if new in (None, "") or old == new:
                continue
            if old in (None, ""):
                setattr(c, fld, new)
                continue
            keep, drop = (new, old) if record_newer else (old, new)
            setattr(c, fld, keep)
            self._audit(
                "field_conflict",
                c.id,
                {
                    "rule": "D6",
                    "field": fld,
                    "kept": keep,
                    "dropped": drop,
                    "old": old,
                    "new": new,
                    "record_ts": ts.isoformat() if ts else None,
                    "contact_ts": m.ts.isoformat() if m.ts else None,
                    "source": f"{rec.platform}:{rec.external_id}",
                },
            )
        c.seniority = seniority_for(c.title, self.cfg)
        if record_newer and ts:
            m.ts = ts
        m.name_key = _name_key(c.first_name, c.last_name)
        m.title, m.focus = (c.title or "").lower(), (c.research_focus or "").lower()

    # ---------------------------------------------------------------- main
    def run(self, records: list[RawRecord]) -> IdentityResult:
        ts_keys = self.cfg.get("timestamp_keys", [])
        focus_keys = self.cfg.get("focus_keys", [])
        for rec in records:
            ref = (rec.platform, str(rec.external_id))
            if ref in self.sources:  # idempotent re-run
                self.res.contact_by_source[ref] = self.sources[ref]
                continue
            first, last = _clean(rec.first_name), _clean(rec.last_name)
            key1 = _clean(rec.email).lower()
            key2 = normalise_email(rec.email, self.aliases)
            domain = normalise_domain(
                rec.org_domain or (key2.rsplit("@", 1)[1] if "@" in key2 else ""), self.aliases
            )
            focus = _clean(_first_of(rec.raw, focus_keys)).lower()
            ts = _parse_ts(_first_of(rec.raw, ts_keys))
            name_key = _name_key(first, last).lower()
            org = self._org(rec.org_name, domain)
            hit = self.match(rec, key1, key2, name_key, domain, focus, _clean(rec.title).lower())
            if hit and hit[0] == "merge":
                _, cid, rule, score = hit
                c = self.contacts[cid]
                src = self._add_source(cid, rec, ts)
                self._merge_fields(c, rec, first, last, org, focus, ts)
                add(
                    self.db,
                    MergeLog(kept_id=cid, merged_id=src.id, rule_id=rule, score=score, decided_by="system"),
                )
                self._audit(
                    "merge",
                    cid,
                    {
                        "rule": rule,
                        "score": score,
                        "source": f"{rec.platform}:{rec.external_id}",
                        "source_row_id": src.id,
                    },
                )
                self.res.merges += 1
                self.res.contact_by_source[ref] = cid
                continue
            c = self._new_contact(rec, key2, first, last, org, focus, ts)
            self._add_source(c.id, rec, ts)
            self.res.contact_by_source[ref] = c.id
            if hit and hit[0] == "d4":
                _, other, score = hit
                add(
                    self.db,
                    MergeLog(
                        kept_id=other, merged_id=c.id, rule_id="D4", score=score, decided_by="pending_review"
                    ),
                )
                self._audit(
                    "review_pair",
                    c.id,
                    {
                        "rule": "D4",
                        "other_contact_id": other,
                        "score": score,
                        "note": "possible job change, never auto-merged",
                    },
                )
                self.res.review_pairs += 1
            elif hit and hit[0] == "d5":
                self._audit("separate", c.id, {"rule": "D5", "note": "same name, different org and focus"})
        self.db.flush()
        return self.res


def resolve(db: Session, records: list[RawRecord], aliases: dict[str, str] | None = None) -> IdentityResult:
    """Create/match Organization, Contact, ContactSource and MergeLog rows for `records` (idempotent)."""
    return _Resolver(db, aliases or {}).run(records)


def attach_source(
    db: Session, contact_id: int, platform: str, external_id: str, raw: dict[str, Any] | None = None
) -> ContactSource:
    """Keep a source record for something that is not a contact list entry (an Outlook thread, a chat).

    Source attribution is never lost (spec M1): every raw record the engine matched to a contact is
    in `contact_source` with its platform and external id. Idempotent per (platform, external_id).
    """
    hit = db.scalars(
        tq(ContactSource, ContactSource.platform == platform, ContactSource.external_id == str(external_id))
    ).first()
    if hit is not None:
        return hit
    row = add(
        db,
        ContactSource(
            contact_id=contact_id, platform=platform, external_id=str(external_id), raw_json=raw or {},
            first_seen=utcnow(),
        ),
    )
    db.flush()
    return row


def ensure_organisation(db: Session, contact: Contact, name: str | None = None) -> Organization | None:
    """Give a contact its organisation from the email domain (reusing a known one), naming it from `name` if new."""
    if contact.org_id or not contact.email_norm or "@" not in contact.email_norm:
        return db.get(Organization, contact.org_id) if contact.org_id else None
    domain = contact.email_norm.rsplit("@", 1)[1]
    org = db.scalars(tq(Organization, Organization.domain == domain)).first()
    if org is None:
        org = add(db, Organization(name=_clean(name) or domain, domain=domain))
        db.flush()
    elif not org.name and name:
        org.name = _clean(name)
    contact.org_id = org.id
    return org
