from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, Text, text as sql_text
from pgvector.sqlalchemy import Vector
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
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    search_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    index_status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    index_error: Mapped[str | None] = mapped_column(Text)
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


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(String(100))
    page: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384).with_variant(JSON(), "sqlite"))
    __table_args__ = (
        Index("ix_chunks_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}).ddl_if(dialect="postgresql"),
        Index("ix_chunks_text", sql_text("to_tsvector('simple'::regconfig, text)"),
              postgresql_using="gin").ddl_if(dialect="postgresql"),
    )


class VerificationRun(Base):
    __tablename__ = "verification_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    left_document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    right_document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    result: Mapped[dict] = mapped_column(JSON_TYPE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
