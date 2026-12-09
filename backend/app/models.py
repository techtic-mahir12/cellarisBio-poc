"""Database models. Tables are created from these on startup (no migrations in a POC).

JSON columns work on both PostgreSQL and the SQLite test database.
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Review(Base):
    """One supplier PPAP package under review."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(200), default="")
    part_number: Mapped[str] = mapped_column(String(100), default="")
    project_reference: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | done | error
    llm_used: Mapped[bool] = mapped_column(default=False)
    synthetic: Mapped[bool] = mapped_column(default=True)  # shown as a banner on screens and in the report
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="Document.id"
    )
    findings: Mapped[list["FindingRow"]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="FindingRow.id"
    )


class Document(Base):
    """One uploaded file and everything extracted from it (DocumentResult as JSON)."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id"), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(Text)
    file_type: Mapped[str] = mapped_column(String(10), default="")
    # pending | processing | ok | no_text_extracted | error
    status: Mapped[str] = mapped_column(String(30), default="pending")
    doc_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    classification_confidence: Mapped[int | None] = mapped_column(Integer, nullable=True)  # percent
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    review: Mapped[Review] = relationship(back_populates="documents")


class FindingRow(Base):
    """One validation finding (schemas.Finding as columns + JSON evidence)."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id"), index=True)
    rule_id: Mapped[str] = mapped_column(String(60))
    type: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10))
    explanation: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str] = mapped_column(Text, default="")
    explanation_source: Mapped[str] = mapped_column(String(10), default="template")
    facts: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)

    review: Mapped[Review] = relationship(back_populates="findings")
