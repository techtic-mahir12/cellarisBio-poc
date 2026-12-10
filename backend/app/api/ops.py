"""Cycle, dashboard, sender health, audit, chat and conference upload."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app import services
from app.api.deps import DB, handle
from app.schemas import ChatRequest, CycleRequest

UPLOAD = File(...)
router = APIRouter()


@router.post("/cycles")
@handle
def cycles(body: CycleRequest | None = None, db: Session = DB):
    b = body or CycleRequest()
    return services.run_cycle(db, b.dataset_dir, b.trigger)


@router.get("/dashboard")
@handle
def dashboard(
    date_from: date | None = None,
    date_to: date | None = None,
    sender: str | None = None,
    channel: str | None = None,
    tier: int | None = None,
    deal_type: str | None = None,
    campaign: str | None = None,
    refresh: bool = False,
    db: Session = DB,
):
    filters = {
        "date_from": date_from,
        "date_to": date_to,
        "sender": sender,
        "channel": channel,
        "tier": tier,
        "deal_type": deal_type,
        "campaign": campaign,
    }
    return services.get_dashboard(db, filters, refresh=refresh)


@router.get("/senders/health")
@handle
def senders_health(db: Session = DB):
    return services.sender_health(db)


@router.get("/audit")
@handle
def audit(q: str | None = None, limit: int = Query(200, ge=1, le=2000), db: Session = DB):
    return services.audit(db, q, limit)


@router.post("/chat")
@handle
def chat(body: ChatRequest, db: Session = DB):
    return services.chat(db, body.session_id, body.text)


@router.post("/conference/uploads")
@handle
def conference_uploads(file: UploadFile = UPLOAD, db: Session = DB):
    data = file.file.read()
    return services.upload_conference(db, file.filename or "upload.bin", data)


@router.get("/testdata/download")
@handle
def download_testdata():
    data, name = services.testdata_zip()
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
