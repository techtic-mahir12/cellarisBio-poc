"""Module 1 pipeline: extract -> classify -> structure -> normalise, one file at a time.

DB-free on purpose: the API stores the results, and eval/run_eval.py calls this directly.
(Validation modules and the report are added in Part 2.)
"""

import logging
from pathlib import Path

from app import classify, extract, structure
from app.config import settings
from app.schemas import Classification, DocumentResult

logger = logging.getLogger(__name__)


def llm_enabled() -> bool:
    """LLM steps run only when switched on AND a key is configured."""
    return bool(settings.use_llm and settings.openai_api_key)


def process_file(path: Path, use_llm: bool | None = None) -> DocumentResult:
    """Run Module 1 on one file. Never raises; problems become status/warnings on the result."""
    path = Path(path)
    use_llm = llm_enabled() if use_llm is None else use_llm
    ex = extract.extract_file(path)
    if ex.status != "ok":
        # No text / unreadable: say so explicitly. Never guess a type, never call it "Other".
        return DocumentResult(
            filename=ex.filename,
            file_type=ex.file_type,
            status="no_text_extracted" if ex.status == "no_text_extracted" else "error",
            status_message=ex.message,
            classification=Classification(doc_type=None, confidence=0.0, method="none", reason=ex.message),
            n_pages=len(ex.pages),
        )
    try:
        classification = classify.classify(ex, use_llm)
        result = structure.structure_document(ex, classification, use_llm)
    except Exception as exc:  # noqa: BLE001 - one bad document must not sink the whole review
        logger.exception("Processing failed for %s", path.name)
        return DocumentResult(
            filename=ex.filename,
            file_type=ex.file_type,
            status="error",
            status_message=f"Processing failed: {exc}",
            classification=Classification(doc_type=None, confidence=0.0, method="none", reason=str(exc)),
            n_pages=len(ex.pages),
        )
    result.status_message = ex.message
    return result


def process_files(paths: list[Path], use_llm: bool | None = None) -> list[DocumentResult]:
    return [process_file(p, use_llm) for p in sorted(paths, key=lambda p: p.name)]
