"""Upload and status API (Module 1). Findings and report endpoints are added in Part 2."""

import re
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Document, Review
from app.report import build_report
from app.review_runner import run_review
from app.schemas import Evidence, Finding, NotChecked

router = APIRouter(prefix="/api/reviews", tags=["reviews"])
DbSession = Annotated[Session, Depends(get_db)]


class DocumentOut(BaseModel):
    id: int
    filename: str
    file_type: str
    status: str
    status_message: str = ""
    doc_type: str | None
    classification_confidence: int | None
    classification_method: str | None = None
    part_number: str | None = None
    revision: str | None = None
    warnings: list[str] = []


class ReviewOut(BaseModel):
    id: int
    supplier_name: str
    part_number: str
    project_reference: str
    status: str
    llm_used: bool
    synthetic: bool = True
    summary: dict
    documents: list[DocumentOut]


def _doc_out(d: Document) -> DocumentOut:
    r = d.result or {}
    field = lambda k: ((r.get(k) or {}).get("value"))  # noqa: E731
    return DocumentOut(
        id=d.id,
        filename=d.filename,
        file_type=d.file_type,
        status=d.status,
        status_message=r.get("status_message", ""),
        doc_type=d.doc_type,
        classification_confidence=d.classification_confidence,
        classification_method=(r.get("classification") or {}).get("method"),
        part_number=field("part_number"),
        revision=field("revision"),
        warnings=r.get("warnings", []),
    )


def _review_out(r: Review) -> ReviewOut:
    return ReviewOut(
        id=r.id,
        supplier_name=r.supplier_name,
        part_number=r.part_number,
        project_reference=r.project_reference,
        status=r.status,
        llm_used=r.llm_used,
        synthetic=r.synthetic,
        summary=r.summary or {},
        documents=[_doc_out(d) for d in r.documents],
    )


def _safe_name(name: str) -> str:
    base = Path(name or "upload").name  # drop any directory part
    return re.sub(r"[^A-Za-z0-9._ \-()]", "_", base)[:150] or "upload"


@router.post("", response_model=ReviewOut, status_code=201)
async def create_review(
    background: BackgroundTasks,
    files: Annotated[list[UploadFile], File()],
    db: DbSession,
    supplier_name: Annotated[str, Form()] = "",
    part_number: Annotated[str, Form()] = "",
    project_reference: Annotated[str, Form()] = "",
    synthetic: Annotated[bool, Form()] = True,
) -> ReviewOut:
    """Upload one supplier PPAP package (PDF, XLSX, XLS, DOCX) and start processing."""
    if not files:
        raise HTTPException(400, "Upload at least one document")
    allowed = set(settings.allowed_extensions)
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in allowed:
            kind = ext or f.filename
            raise HTTPException(400, f"Unsupported file type '{kind}'. Allowed: {sorted(allowed)}")

    review = Review(supplier_name=supplier_name, part_number=part_number,
                    project_reference=project_reference, synthetic=synthetic)
    db.add(review)
    db.flush()
    target = settings.upload_dir / str(review.id)
    target.mkdir(parents=True, exist_ok=True)
    limit = settings.max_upload_mb * 1024 * 1024
    for f in files:
        data = await f.read()
        if len(data) > limit:
            db.rollback()
            raise HTTPException(413, f"{f.filename} is larger than {settings.max_upload_mb} MB")
        name = _safe_name(f.filename or "upload")
        stored = target / f"{uuid.uuid4().hex[:8]}_{name}"
        stored.write_bytes(data)
        db.add(Document(review_id=review.id, filename=name, stored_path=str(stored)))
    db.commit()
    db.refresh(review)
    background.add_task(run_review, review.id)
    return _review_out(review)


@router.get("/{review_id}", response_model=ReviewOut)
def get_review(review_id: int, db: DbSession) -> ReviewOut:
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(404, "Review not found")
    return _review_out(review)


@router.get("/{review_id}/documents/{doc_id}")
def get_document(review_id: int, doc_id: int, db: DbSession) -> dict:
    """Full structured JSON (every value with source page and confidence) for one document."""
    doc = db.get(Document, doc_id)
    if doc is None or doc.review_id != review_id:
        raise HTTPException(404, "Document not found")
    return doc.result or {"filename": doc.filename, "status": doc.status}


class FindingOut(BaseModel):
    id: int
    rule_id: str
    type: str
    category: str
    title: str
    priority: str
    explanation: str
    action: str
    explanation_source: str
    facts: dict
    evidence: list[Evidence]


class FindingsOut(BaseModel):
    review_id: int
    status: str
    synthetic: bool
    overall_status: str | None
    counts: dict
    findings: list[FindingOut]
    not_checked: list[NotChecked]


def _get_review(db: Session, review_id: int) -> Review:
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(404, "Review not found")
    return review


@router.get("/{review_id}/findings", response_model=FindingsOut)
def get_findings(review_id: int, db: DbSession) -> FindingsOut:
    """Findings with explanation, recommended action and evidence (document, page, values)."""
    r = _get_review(db, review_id)
    s = r.summary or {}
    return FindingsOut(
        review_id=r.id, status=r.status, synthetic=r.synthetic, overall_status=s.get("overall_status"),
        counts={"by_category": s.get("by_category", {}), "by_priority": s.get("by_priority", {}),
                "total": s.get("total", 0)},  # fmt: skip
        findings=[FindingOut(id=f.id, rule_id=f.rule_id, type=f.type, category=f.category, title=f.title,
                             priority=f.priority, explanation=f.explanation, action=f.action,
                             explanation_source=f.explanation_source, facts=f.facts, evidence=f.evidence)
                  for f in r.findings],  # fmt: skip
        not_checked=[NotChecked(**n) for n in s.get("not_checked", [])],
    )


@router.get("/{review_id}/report.pdf")
def get_report(review_id: int, db: DbSession) -> Response:
    r = _get_review(db, review_id)
    if r.status != "done":
        raise HTTPException(409, "Review is not finished yet")
    s = r.summary or {}
    findings = [Finding(rule_id=f.rule_id, type=f.type, category=f.category, title=f.title, priority=f.priority,
                        facts=f.facts, evidence=f.evidence, explanation=f.explanation, action=f.action,
                        explanation_source=f.explanation_source) for f in r.findings]  # fmt: skip
    docs = [{"filename": d.filename, "doc_type": d.doc_type, "status": d.status,
             "classification_confidence": d.classification_confidence} for d in r.documents]  # fmt: skip
    pdf = build_report(
        {"supplier_name": r.supplier_name, "part_number": r.part_number,
         "project_reference": r.project_reference, "review_id": r.id},
        docs, findings, [NotChecked(**n) for n in s.get("not_checked", [])],
        s.get("overall_status", "Engineering review required"), r.synthetic,
    )  # fmt: skip
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="ppap_review_{r.id}.pdf"'})  # fmt: skip
