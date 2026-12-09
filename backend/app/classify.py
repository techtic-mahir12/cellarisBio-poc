"""Step 3: document classification. LLM first, keyword scoring as the fallback.

A document with no extractable text is never classified (it is not silently called "Other"):
the caller marks it "no text extracted - manual review" before this module is reached.
"""

import logging

from app import llm
from app.config import load_yaml
from app.extract import Extracted
from app.schemas import Classification, DocType

logger = logging.getLogger(__name__)

_VALID = {t.value for t in DocType}


def keyword_classify(ex: Extracted) -> Classification:
    """Weighted keyword scoring on the filename and text. Title-zone hits count more."""
    cfg = load_yaml("classification")
    text = ex.full_text.lower()
    title = (ex.filename.lower() + " " + text[: cfg["title_chars"]]).replace("_", " ")
    scores: dict[str, float] = {}
    for doc_type, rules in cfg["types"].items():
        score = 0.0
        for rule in rules:
            kw = rule["kw"]
            in_title = title.count(kw)
            in_body = min(text.count(kw), 3)  # cap so one repeated word cannot dominate
            score += rule["w"] * (in_title * cfg["title_multiplier"] + in_body * cfg["body_weight"])
        scores[doc_type] = score
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, best_score), (_, second_score) = ranked[0], ranked[1]
    if best_score < cfg["min_score"] or best_score - second_score < cfg["min_margin"]:
        return Classification(
            doc_type=DocType.OTHER,
            confidence=0.5,
            method="keyword",
            reason=f"No type scored clearly (best {best} = {best_score:.1f}); treated as supporting document",
        )
    confidence = round(min(0.95, 0.5 + 0.45 * (best_score - second_score) / max(best_score, 1.0)), 2)
    return Classification(
        doc_type=DocType(best),
        confidence=confidence,
        method="keyword",
        reason=f"Keyword score {best_score:.1f} vs next {second_score:.1f}",
    )


def llm_classify(ex: Extracted) -> Classification:
    """Ask the LLM. Raises on any failure so the caller can fall back to keywords."""
    prompts = load_yaml("prompts")
    cfg = load_yaml("classification")
    prompt = prompts["classify"].format(filename=ex.filename, text=ex.full_text[: cfg["llm_text_chars"]])
    data = llm.extract_json(prompt, prompts["classify_schema"].format(), system=prompts["system"])
    doc_type = str(data.get("doc_type", "")).strip().lower()
    if doc_type not in _VALID:
        raise ValueError(f"LLM returned unknown doc_type {doc_type!r}")
    return Classification(
        doc_type=DocType(doc_type),
        confidence=float(max(0.0, min(1.0, data.get("confidence", 0.0)))),
        method="llm",
        reason=str(data.get("reason", ""))[:300],
    )


def classify(ex: Extracted, use_llm: bool) -> Classification:
    """Classify one readable document."""
    if ex.json_spec is not None and "characteristics" in ex.json_spec:
        return Classification(
            doc_type=DocType.ENGINEERING_DRAWING,
            confidence=1.0,
            method="json_spec",
            reason="Manually verified specification JSON",
        )
    kw = keyword_classify(ex)
    if not use_llm:
        return kw
    try:
        result = llm_classify(ex)
    except Exception as exc:  # noqa: BLE001 - network, key, parse errors all mean "use keywords"
        logger.warning("LLM classification failed for %s: %s", ex.filename, exc)
        why = f"LLM failed ({exc}); {kw.reason}"
        return kw.model_copy(update={"method": "keyword_fallback", "reason": why})
    if result.confidence < load_yaml("classification")["llm_min_confidence"]:
        why = f"LLM unsure ({result.confidence:.2f}); {kw.reason}"
        return kw.model_copy(update={"method": "keyword_fallback", "reason": why})
    return result
