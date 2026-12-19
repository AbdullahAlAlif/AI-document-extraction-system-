"""Add search, vector chunks and verification history.

Revision ID: 002_search
Revises: 001_documents
"""
import json
from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from pgvector.sqlalchemy import Vector

revision = "002_search"
down_revision = "001_documents"
branch_labels = None
depends_on = None



import json
import re


def frozen_chunks(extracted_text: str | None, invoices: list[dict], size=1200, overlap=150, filename=None):
    """Keep PDF page references. Add current structured results for corrected fields."""
    sections = re.split(r"(?m)^--- Page (\d+) ---[ \t]*\n?", extracted_text or "")
    sources = [(None, "filename", filename)] if filename else []
    if sections[0].strip():
        sources.append((None, "text", sections[0]))
    for i in range(1, len(sections), 2):
        sources.append((int(sections[i]), "text", sections[i + 1]))
    sources.extend((None, "invoice", json.dumps(data, ensure_ascii=False)) for data in invoices)
    for page, kind, text in sources:
        text = text.replace("\x00", "").strip()
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            yield {"page": page, "kind": kind, "text": text[start:end]}
            if end == len(text):
                break
            start = end - overlap


def upgrade():
    postgres = op.get_bind().dialect.name == "postgresql"
    if postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("documents", sa.Column("search_text", sa.Text(), nullable=False, server_default=""))
    op.add_column("documents", sa.Column("search_revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("documents", sa.Column("index_status", sa.String(20), nullable=False, server_default="pending"))
    op.add_column("documents", sa.Column("index_error", sa.Text()))
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("page", sa.Integer()),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384).with_variant(sa.JSON(), "sqlite"), nullable=True),
    )
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_table(
        "verification_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("left_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("right_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("result", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    # Populate keyword search for existing documents. Vector indexing is queued separately.
    if not op.get_context().as_sql:
        conn = op.get_bind()
        docs = sa.table("documents", sa.column("id"), sa.column("filename"), sa.column("extracted_text"),
                        sa.column("search_text"))
        inv = sa.table("invoices", sa.column("document_id"), sa.column("data", sa.JSON()))
        chunk_table = sa.table("document_chunks", *(sa.column(n) for n in
            ("id", "document_id", "revision", "model", "page", "kind", "text")))
        for row in conn.execute(sa.select(docs.c.id, docs.c.filename, docs.c.extracted_text)).mappings():
            values = conn.scalars(sa.select(inv.c.data).where(inv.c.document_id == row["id"])).all()
            body = "\n".join([row["filename"], row["extracted_text"] or "",
                              *(json.dumps(v, ensure_ascii=False) for v in values)]).replace("\x00", "")
            conn.execute(docs.update().where(docs.c.id == row["id"]).values(search_text=body))
            batch = []
            for part in frozen_chunks(row["extracted_text"], values, filename=row["filename"]):
                batch.append({"id": str(uuid4()), "document_id": row["id"], "revision": 0,
                              "model": "BAAI/bge-small-en-v1.5", **part})
                if len(batch) == 500:
                    conn.execute(chunk_table.insert(), batch)
                    batch.clear()
            if batch:
                conn.execute(chunk_table.insert(), batch)
    if postgres:
        op.execute("CREATE INDEX ix_chunks_text ON document_chunks USING gin (to_tsvector('simple'::regconfig, text))")
        op.create_index("ix_chunks_embedding", "document_chunks", ["embedding"], postgresql_using="hnsw",
                        postgresql_ops={"embedding": "vector_cosine_ops"})


def downgrade():
    op.drop_table("verification_runs")
    op.drop_table("document_chunks")
    for field in ("index_error", "index_status", "search_revision", "search_text"):
        op.drop_column("documents", field)
