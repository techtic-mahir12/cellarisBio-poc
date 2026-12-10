"""One helper for tenant filtering, so no query forgets it (the demo runs a single tenant)."""

from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import TENANT_ID

T = TypeVar("T")


def tq(model: type[T], *where: Any) -> Select:
    """`select(model)` filtered to the current tenant, plus any extra conditions."""
    return select(model).where(model.tenant_id == TENANT_ID, *where)  # type: ignore[attr-defined]


def add(db: Session, obj: T) -> T:
    """Add an object stamped with the current tenant."""
    obj.tenant_id = TENANT_ID  # type: ignore[attr-defined]
    db.add(obj)
    return obj
