"""Structured JSON for every PPAP document. One consistent shape, always with provenance.

Rules: every extracted value carries source_document, source_page and confidence. Missing values
stay None; nothing is filled in or invented. Numbers are Decimal (never float) so tolerance maths
in later modules is exact.
"""

from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class DocType(str, Enum):
    ENGINEERING_DRAWING = "engineering_drawing"
    PROCESS_FLOW_DIAGRAM = "process_flow_diagram"
    PFMEA = "pfmea"
    CONTROL_PLAN = "control_plan"
    DIMENSIONAL_INSPECTION_REPORT = "dimensional_inspection_report"
    MATERIAL_TEST_REPORT = "material_test_report"
    OTHER = "other"


DocStatus = Literal["ok", "no_text_extracted", "error"]
Method = Literal["table", "regex", "llm", "keyword", "json_spec", "none"]
CharKind = Literal["bilateral", "limits", "max", "min", "not_checkable"]


class Provenance(BaseModel):
    """Where a value came from and how sure we are."""

    source_document: str
    source_page: int | None = None  # PDF page, spreadsheet sheet number, 1 for DOCX
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    method: Method = "table"


class HeaderField(Provenance):
    """A document-level field such as part number or revision. value None = not found."""

    value: str | None = None
    normalized: str | None = None


class Classification(BaseModel):
    doc_type: DocType | None  # None only when no text could be extracted
    confidence: float = Field(ge=0.0, le=1.0)
    method: Literal["llm", "keyword", "keyword_fallback", "json_spec", "none"]
    reason: str = ""


class SpecialChar(BaseModel):
    is_special: bool = False
    cls: str | None = None  # "CC", "SC", "KC" or "special"
    raw: str | None = None  # the marker exactly as written
    recognised: bool = True  # False when a marker was present but not in config


class DrawingChar(Provenance):
    """One drawing requirement. Tolerances are signed offsets from nominal (lower_tol <= 0)."""

    characteristic_id: str | None = None
    characteristic_id_norm: str | None = None
    name: str | None = None
    kind: CharKind
    nominal: Decimal | None = None
    upper_tol: Decimal | None = None
    lower_tol: Decimal | None = None
    lower_limit: Decimal | None = None  # explicit limits only (limit dims, min)
    upper_limit: Decimal | None = None  # explicit limits only (limit dims, max)
    unit: str | None = None
    unit_raw: str | None = None
    special: SpecialChar = Field(default_factory=SpecialChar)
    not_checkable_reason: str | None = None  # set when kind == "not_checkable"
    raw_spec: str | None = None


class Sample(BaseModel):
    sample_ref: str | None = None
    value: Decimal | None = None  # None when blank or non-numeric; see raw
    raw: str | None = None
    source_page: int | None = None


class InspectionChar(Provenance):
    """One measured characteristic with every sample, not one value per characteristic."""

    characteristic_id: str | None = None
    characteristic_id_norm: str | None = None
    name: str | None = None
    unit: str | None = None
    unit_raw: str | None = None
    reported_spec: str | None = None  # the supplier's own spec text, kept for comparison only
    samples: list[Sample] = Field(default_factory=list)


class PfmeaRow(Provenance):
    step_no: str | None = None
    process_step: str | None = None
    failure_mode: str | None = None
    effect: str | None = None
    severity: int | None = None
    occurrence: int | None = None
    detection: int | None = None
    cause: str | None = None
    prevention_controls: str | None = None
    detection_controls: str | None = None
    characteristic_ref: str | None = None
    characteristic_ref_norm: str | None = None
    special: SpecialChar = Field(default_factory=SpecialChar)


class ControlPlanRow(Provenance):
    step_no: str | None = None
    process_step: str | None = None
    characteristic: str | None = None
    characteristic_ref: str | None = None
    characteristic_ref_norm: str | None = None
    specification: str | None = None
    technique: str | None = None
    sample_size: str | None = None
    frequency: str | None = None
    control_method: str | None = None
    reaction_plan: str | None = None
    special: SpecialChar = Field(default_factory=SpecialChar)


class ProcessStep(Provenance):
    step_no: str | None = None
    description: str | None = None
    step_type: str | None = None


class MaterialProperty(Provenance):
    name: str
    value: str | None = None
    unit: str | None = None


class DocumentResult(BaseModel):
    """Everything known about one uploaded document. This is what gets stored and shown."""

    filename: str
    file_type: str
    status: DocStatus = "ok"
    status_message: str = ""
    classification: Classification
    part_number: HeaderField | None = None
    revision: HeaderField | None = None
    material: HeaderField | None = None
    supplier: HeaderField | None = None
    drawing_characteristics: list[DrawingChar] = Field(default_factory=list)
    inspection_results: list[InspectionChar] = Field(default_factory=list)
    pfmea_rows: list[PfmeaRow] = Field(default_factory=list)
    control_plan_rows: list[ControlPlanRow] = Field(default_factory=list)
    process_steps: list[ProcessStep] = Field(default_factory=list)
    material_properties: list[MaterialProperty] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    n_pages: int = 0

    @property
    def doc_type(self) -> DocType | None:
        return self.classification.doc_type


# --- validation findings (Part 2) --------------------------------------------------------------

Priority = Literal["High", "Medium", "Low"]
Category = Literal["completeness", "consistency", "dimensional", "fmea_cp"]


class Evidence(BaseModel):
    """One piece of proof for a finding: which document, which page, which values."""

    document: str
    page: int | None = None
    values: dict[str, str] = Field(default_factory=dict)  # label -> value exactly as extracted
    note: str = ""


class Finding(BaseModel):
    """A review finding. `facts` is the only source of numbers for the explanation text."""

    rule_id: str
    type: str  # e.g. out_of_tolerance, revision_mismatch (see config/rules.yaml priority)
    category: Category
    title: str
    priority: Priority
    facts: dict[str, str] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    explanation: str = ""
    action: str = ""
    explanation_source: Literal["template", "llm"] = "template"


class NotChecked(BaseModel):
    """A characteristic the tool did not verify, with the reason. Never counted as a pass."""

    characteristic_id: str | None = None
    name: str | None = None
    reason: str
    document: str
    page: int | None = None


class ValidationResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    not_checked: list[NotChecked] = Field(default_factory=list)
