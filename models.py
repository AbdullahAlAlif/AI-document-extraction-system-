from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db_base import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")


def utcnow():
    return datetime.now(timezone.utc)


def new_id():
    return str(uuid4())


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    filename: Mapped[str] = mapped_column(Text)
    storage_name: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    run_token: Mapped[str] = mapped_column(String(36), default=new_id)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    invoices: Mapped[list["InvoiceRecord"]] = relationship(cascade="all, delete-orphan", back_populates="document")
    history: Mapped[list["ProcessingEvent"]] = relationship(cascade="all, delete-orphan", order_by="ProcessingEvent.id")


class InvoiceRecord(Base):
    __tablename__ = "invoices"
    __table_args__ = (Index("ix_invoice_identity", "supplier_key", "number_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    supplier_key: Mapped[str | None] = mapped_column(Text)
    number_key: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON_TYPE)
    source: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    document: Mapped[Document] = relationship(back_populates="invoices")
    issues: Mapped[list["ValidationErrorRecord"]] = relationship(cascade="all, delete-orphan")


class ValidationErrorRecord(Base):
    __tablename__ = "validation_errors"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    rule: Mapped[str] = mapped_column(String(80))
    field: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)


class ProcessingEvent(Base):
    __tablename__ = "processing_history"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
