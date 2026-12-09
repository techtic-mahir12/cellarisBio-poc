"""Validation rules. Each rule module exposes run(results, ...) and returns Findings with evidence."""

from decimal import Decimal

from app.config import load_yaml
from app.schemas import Category, DocType, DocumentResult, Evidence, Finding


def priority_for(finding_type: str) -> str:
    """Fixed priority per finding type from config/rules.yaml (pending JG confirmation)."""
    return load_yaml("rules")["priority"].get(finding_type, "Medium")


def severity_priority(severity: int | None) -> str:
    """PFMEA severity -> priority (config/rules.yaml severity_priority). Unknown severity = Medium."""
    cfg = load_yaml("rules")["severity_priority"]
    if severity is None:
        return "Medium"
    if severity >= cfg["high_min"]:
        return "High"
    return "Medium" if severity >= cfg["medium_min"] else "Low"


def docs_of(results: list[DocumentResult], doc_type: DocType) -> list[DocumentResult]:
    return [r for r in results if r.status == "ok" and r.doc_type == doc_type]


def fmt(d: Decimal | None) -> str:
    """Decimal as plain text without exponent or trailing zeros ('20.0500' -> '20.05')."""
    if d is None:
        return ""
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def ev(document: str, page: int | None, note: str = "", **values: object) -> Evidence:
    """Evidence item. Values are stored as text exactly as given (None values are dropped)."""
    return Evidence(
        document=document, page=page, note=note,
        values={k.replace("_", " "): str(v) for k, v in values.items() if v not in (None, "")},
    )  # fmt: skip


def not_comparable(category: Category, left: str, right: str, reason: str, page: int | None = None) -> Finding:
    """One honest finding instead of dozens of false ones when extraction is too poor to compare."""
    return Finding(
        rule_id=f"{category}.comparison_not_possible", type="comparison_not_possible", category=category,
        title=f"Could not compare {left} with {right}: {reason} (manual review required)",
        priority=priority_for("comparison_not_possible"),
        facts={"left": left, "right": right, "reason": reason},
        evidence=[ev(left, page, reason), ev(right, None, reason)],
    )
