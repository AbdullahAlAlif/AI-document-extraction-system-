"""Create document processing tables.

Revision ID: 001_documents
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "001_documents"
down_revision = None
branch_labels = None
depends_on = None


def json_type():
    return sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade():
    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("storage_name", sa.Text(), nullable=False, unique=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("run_token", sa.String(36), nullable=False),
        sa.Column("extracted_text", sa.Text()),
        sa.Column("metadata_json", json_type(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_table(
        "invoices",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_key", sa.Text()),
        sa.Column("number_key", sa.Text()),
        sa.Column("data", json_type(), nullable=False),
        sa.Column("source", json_type(), nullable=False),
    )
    op.create_index("ix_invoices_document_id", "invoices", ["document_id"])
    op.create_index("ix_invoice_identity", "invoices", ["supplier_key", "number_key"])
    op.create_table(
        "validation_errors",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("invoice_id", sa.String(36), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule", sa.String(80), nullable=False),
        sa.Column("field", sa.String(80), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
    )
    op.create_index("ix_validation_errors_invoice_id", "validation_errors", ["invoice_id"])
    op.create_table(
        "processing_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("details", json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_processing_history_document_id", "processing_history", ["document_id"])


def downgrade():
    op.drop_table("processing_history")
    op.drop_table("validation_errors")
    op.drop_table("invoices")
    op.drop_table("documents")
