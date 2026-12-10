"""Read endpoints: contacts and deals."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy.orm import Session

from app import services
from app.api.deps import DB, handle

router = APIRouter()


@router.get("/contacts")
@handle
def contacts(
    q: str | None = None,
    tier: int | None = None,
    deal_type: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    sender: str | None = None,
    platform: str | None = None,
    webinar_attended: bool | None = None,
    attended_since: str | None = None,
    engaged: bool | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = DB,
):
    return services.search_contacts(
        db,
        q,
        tier,
        deal_type,
        status,
        stage,
        sender,
        platform,
        webinar_attended,
        attended_since,
        engaged,
        limit,
        offset,
    )


@router.get("/contacts/{contact_id}")
@handle
def contact(contact_id: int, db: Session = DB):
    return services.get_contact(db, contact_id)


@router.get("/deals")
@handle
def deals(
    stage: str | None = None,
    deal_type: str | None = None,
    tier: int | None = None,
    in_review: bool | None = None,
    view: str = "list",
    db: Session = DB,
):
    """`view=list` (default) returns a list of deals; `view=pipeline` returns the board/matrix."""
    if view == "pipeline":
        return services.get_pipeline(db, deal_type, tier)
    return services.list_deals(db, stage, deal_type, tier, in_review)


@router.get("/deals/{deal_id}")
@handle
def deal(deal_id: int, db: Session = DB):
    return services.get_deal(db, deal_id)
