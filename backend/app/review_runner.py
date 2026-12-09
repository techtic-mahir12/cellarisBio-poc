"""Runs Module 1 for a stored review and writes results back to the database."""

import logging
import shutil
from pathlib import Path

from app import pipeline, validation
from app.config import load_yaml, settings
from app.db import SessionLocal
from app.models import Document, FindingRow, Review
from app.schemas import DocumentResult

logger = logging.getLogger(__name__)


def build_summary(documents: list[Document]) -> dict:
    """Counts the dashboard needs after Module 1. Completeness uses config/rules.yaml."""
    by_type: dict[str, int] = {}
    for d in documents:
        if d.doc_type:
            by_type[d.doc_type] = by_type.get(d.doc_type, 0) + 1
    required = load_yaml("rules")["required_documents"]
    return {
        "documents_total": len(documents),
        "documents_processed": sum(1 for d in documents if d.status in ("ok", "no_text_extracted", "error")),
        "by_type": by_type,
        "required_documents": required,
        "missing_required": [t for t in required if t not in by_type],
        "needs_manual_review": [d.filename for d in documents if d.status in ("no_text_extracted", "error")],
    }


def _relabel_source(result, filename: str) -> None:
    """Point every value's source_document at the uploaded file name (not the stored name)."""
    headers = (result.part_number, result.revision, result.material, result.supplier)
    tables = (result.drawing_characteristics, result.inspection_results, result.pfmea_rows,
              result.control_plan_rows, result.process_steps, result.material_properties)  # fmt: skip
    for item in [h for h in headers if h] + [row for rows in tables for row in rows]:
        item.source_document = filename


def run_validation(db, review: Review, use_llm: bool) -> None:
    """Modules 2-4 on the stored Module 1 results; findings and counts are stored on the review."""
    results = [DocumentResult(**d.result) for d in review.documents if d.result]
    out = validation.validate(results, review.part_number or None, use_llm)
    for old in list(review.findings):
        db.delete(old)
    for f in out.findings:
        review.findings.append(FindingRow(**f.model_dump(mode="json")))
    manual = review.summary.get("needs_manual_review", [])
    review.summary = {
        **review.summary,
        **validation.summary_counts(out.findings),
        "overall_status": validation.overall_status(out.findings, manual),
        "not_checked": [n.model_dump(mode="json") for n in out.not_checked],
    }


def run_review(review_id: int) -> None:
    """Process every document of a review. Called as a background task; opens its own session."""
    db = SessionLocal()
    try:
        review = db.get(Review, review_id)
        if review is None:
            return
        use_llm = pipeline.llm_enabled()
        review.llm_used = use_llm
        for doc in review.documents:
            doc.status = "processing"
            db.commit()
            result = pipeline.process_file(Path(doc.stored_path), use_llm)
            result.filename = doc.filename  # show the name the user uploaded, not the stored name
            _relabel_source(result, doc.filename)
            doc.file_type = result.file_type
            doc.status = result.status
            doc.doc_type = result.doc_type.value if result.doc_type else None
            doc.classification_confidence = round(result.classification.confidence * 100)
            doc.result = result.model_dump(mode="json")
            db.commit()
        review.summary = build_summary(review.documents)
        run_validation(db, review, use_llm)
        review.status = "done"
        db.commit()
    except Exception:
        logger.exception("Review %s failed", review_id)
        db.rollback()
        review = db.get(Review, review_id)
        if review is not None:
            review.status = "error"
            db.commit()
    finally:
        db.close()
        if settings.delete_uploads_after_review:
            shutil.rmtree(settings.upload_dir / str(review_id), ignore_errors=True)
