from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.tenancy import add


def log(db: Session, actor: str, entity: str, entity_id, event: str, detail: dict | None = None) -> AuditLog:
    """Add an audit row (no commit)."""
    row = AuditLog(
        actor=actor,
        entity=entity,
        entity_id=None if entity_id is None else str(entity_id),
        event=event,
        detail_json=detail or {},
    )
    return add(db, row)
