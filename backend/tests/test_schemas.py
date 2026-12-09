import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    Classification,
    DocType,
    DocumentResult,
    DrawingChar,
    HeaderField,
    InspectionChar,
    Sample,
)


def test_every_value_carries_provenance():
    with pytest.raises(ValidationError):
        HeaderField(value="B")  # source_document is required
    hf = HeaderField(source_document="d.pdf", source_page=2, confidence=0.9, method="regex", value="B")
    assert (hf.source_document, hf.source_page, hf.confidence) == ("d.pdf", 2, 0.9)


def test_confidence_is_bounded():
    with pytest.raises(ValidationError):
        HeaderField(source_document="d.pdf", confidence=1.5)


def test_missing_values_stay_none():
    c = DrawingChar(source_document="d.pdf", kind="not_checkable", not_checkable_reason="Basic dimension")
    assert c.nominal is None and c.upper_tol is None and c.lower_limit is None  # nothing filled in


def test_kind_is_restricted():
    with pytest.raises(ValidationError):
        DrawingChar(source_document="d.pdf", kind="roughly")


def test_decimals_survive_json_exactly():
    c = DrawingChar(source_document="d.pdf", kind="limits", lower_limit=Decimal("19.95"), upper_limit=Decimal("20.05"))
    dumped = json.dumps(c.model_dump(mode="json"))
    assert '"19.95"' in dumped and '"20.05"' in dumped  # strings, not floats
    assert DrawingChar.model_validate_json(json.dumps(c.model_dump(mode="json"))).upper_limit == Decimal("20.05")


def test_inspection_keeps_every_sample_and_raw_text():
    ic = InspectionChar(
        source_document="i.xlsx",
        characteristic_id="C01",
        samples=[Sample(sample_ref="S1", value=Decimal("20.01"), raw="20.01"), Sample(sample_ref="S2", raw="OK")],
    )
    assert len(ic.samples) == 2 and ic.samples[1].value is None and ic.samples[1].raw == "OK"


def test_document_result_round_trip_and_doc_type():
    r = DocumentResult(
        filename="x.pdf", file_type="pdf", classification=Classification(doc_type=DocType.PFMEA, confidence=0.9, method="llm")
    )
    assert r.doc_type is DocType.PFMEA
    again = DocumentResult.model_validate(r.model_dump(mode="json"))
    assert again.doc_type is DocType.PFMEA and again.status == "ok"
    none_type = DocumentResult(
        filename="s.pdf", file_type="pdf", status="no_text_extracted",
        classification=Classification(doc_type=None, confidence=0.0, method="none"),
    )  # fmt: skip
    assert none_type.doc_type is None
