"""Base mock adapter: fixture JSON in (inbound), guarded local outbox out (outbound).

Outbound methods (`enrol`, `pause_enrolment`, `send`, `create_draft`, `create_task`) call
`guards.guard_check` FIRST. A blocked call writes nothing to the outbox and returns
`{"ok": False, "blocked": True, "guard": ..., "reason": ...}`; an allowed call writes one outbox line and
returns `{"ok": True, ...}`.

Guard exemptions (see guards.py): `pause_enrolment` is never blocked, whatever the contact's state, because
stopping outreach must always work. Tasks and drafts are NOT exempt from G1: a suppressed contact gets no
task or draft (the spec's invariant is "0 actions to suppressed contacts").
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.engine.adapters import outbox
from app.engine.guards import guard_check
from app.engine.types import RawCampaign, RawEnrollment, RawEvent, RawRecord

DEFAULT_SENDERS = {"outlook": "elmar", "apollo": "alexa", "instantly": "amanda"}


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


class MockAdapter:
    platform = ""
    fixture = ""  # file name under fixtures/

    def __init__(self, dataset_dir: str | Path | None = None, db: Session | None = None) -> None:
        self.dataset_dir = Path(dataset_dir) if dataset_dir else None
        self.db = db
        self._data: dict | None = None

    # ---- inbound -------------------------------------------------------------------------------
    def fetch(self) -> dict:
        if self._data is None:
            if self.dataset_dir is None or not self.fixture:
                self._data = {}
            else:
                self._data = read_json(self.dataset_dir / "fixtures" / self.fixture)
        return self._data

    def campaigns(self) -> list[RawCampaign]:
        return []

    def records(self) -> list[RawRecord]:
        return []

    def events(self) -> list[RawEvent]:
        return []

    def enrollments(self) -> list[RawEnrollment]:
        return []

    # ---- outbound (always guarded) ---------------------------------------------------------------
    def _guarded(
        self,
        atype: str,
        contact_ref: Any,
        payload: dict,
        *,
        db: Session | None,
        sender_key: str | None,
        tier: int | None,
        folder: str | None = None,
    ) -> dict:
        session = db or self.db
        if session is None:
            raise ValueError("outbound calls need a db session (pass db=... or build the adapter with db)")
        cid = _contact_id(contact_ref)
        sender = sender_key or DEFAULT_SENDERS.get(self.platform)
        action = {"contact_id": cid, "type": atype, "sender_key": sender, "channel": self.platform}
        if tier is not None:
            action["tier"] = tier
        if folder is not None:
            action["folder"] = folder
        res = guard_check(session, action)
        if not res.allowed:
            return {"ok": False, "blocked": True, "guard": res.guard, "reason": res.reason}
        body = {"contact_id": cid, "sender_key": sender, **payload}
        outbox.write_line(self.platform, atype, body)
        return {"ok": True, "platform": self.platform, "type": atype, **body}

    def enrol(
        self,
        contact_ref: Any,
        bucket_key: str,
        *,
        db: Session | None = None,
        sender_key: str | None = None,
        tier: int | None = None,
    ) -> dict:
        return self._guarded(
            "enrol", contact_ref, {"bucket_key": bucket_key}, db=db, sender_key=sender_key, tier=tier
        )

    def pause_enrolment(
        self,
        contact_ref: Any,
        *,
        db: Session | None = None,
        reason: str | None = None,
        sender_key: str | None = None,
    ) -> dict:
        return self._guarded(
            "pause", contact_ref, {"reason": reason}, db=db, sender_key=sender_key, tier=None
        )

    def send(
        self,
        contact_ref: Any,
        subject: str,
        body: str,
        *,
        db: Session | None = None,
        sender_key: str | None = None,
        tier: int | None = None,
    ) -> dict:
        return self._guarded(
            "send", contact_ref, {"subject": subject, "body": body}, db=db, sender_key=sender_key, tier=tier
        )

    def create_draft(
        self,
        contact_ref: Any,
        subject: str,
        body: str,
        *,
        db: Session | None = None,
        sender_key: str | None = None,
        tier: int | None = None,
        folder: str = "outlook_drafts",
    ) -> dict:
        return self._guarded(
            "draft",
            contact_ref,
            {"subject": subject, "body": body, "folder": folder},
            db=db,
            sender_key=sender_key,
            tier=tier,
            folder=folder,
        )

    def create_task(
        self,
        contact_ref: Any,
        kind: str,
        note: str = "",
        *,
        db: Session | None = None,
        sender_key: str | None = None,
        tier: int | None = None,
    ) -> dict:
        return self._guarded(
            "task", contact_ref, {"kind": kind, "note": note}, db=db, sender_key=sender_key, tier=tier
        )


def _contact_id(ref: Any) -> int | None:
    if isinstance(ref, dict):
        return ref.get("contact_id") or ref.get("id")
    return getattr(ref, "id", ref)
