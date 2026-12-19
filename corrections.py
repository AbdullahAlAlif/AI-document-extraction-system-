"""Audited invoice corrections with optimistic revision checking."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from documents_api import find_doc, get_db
from jobs import event, lock_id
from models import InvoiceRecord, ValidationErrorRecord
from search_index import build_search_text, queue_index, refresh_chunks
from schemas import Invoice
from validation import identity, validate_invoice

router = APIRouter(tags=["corrections"])


class InvoiceChanges(Invoice):
    model_config = ConfigDict(extra="forbid")


class Correction(BaseModel):
    expected_revision: int = Field(ge=0)
    changes: InvoiceChanges
    reviewer: str | None = Field(default=None, max_length=200)


@router.patch("/documents/{doc_id}/invoices/{invoice_id}")
def correct_invoice(doc_id: str, invoice_id: str, body: Correction, db: Session = Depends(get_db)):
    doc = find_doc(db, doc_id, lock=True)
    if doc.status not in {"completed", "needs_review"}:
        raise HTTPException(409, "Wait for processing to finish before correcting")
    if doc.search_revision != body.expected_revision:
        raise HTTPException(409, "Document changed; reload before correcting")
    record = next((r for r in doc.invoices if r.id == invoice_id), None)
    if not record:
        raise HTTPException(404, "Invoice not found in this document")
    changes = body.changes.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Provide at least one field to correct")
    before = dict(record.data)
    try:
        updated = Invoice.model_validate({**before, **changes})
    except ValidationError as exc:
        raise HTTPException(422, "Invalid invoice values") from exc
    key = identity(updated)
    if key and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id(key)})
    duplicate = bool(key and db.scalar(select(InvoiceRecord.id).where(
        InvoiceRecord.id != record.id, InvoiceRecord.supplier_key == key[0],
        InvoiceRecord.number_key == key[1]).limit(1)))
    issues = validate_invoice(updated, duplicate=duplicate)
    record.data = updated.model_dump(mode="json")
    record.supplier_key, record.number_key = key if key else (None, None)
    record.issues.clear()
    record.issues.extend(ValidationErrorRecord(**issue.model_dump()) for issue in issues)
    record.source = {**record.source, "missing_fields": [
        field for field in ("invoice_number", "invoice_date", "supplier_name", "customer_name",
                             "subtotal", "tax", "total", "currency", "line_items")
        if not getattr(updated, field) and getattr(updated, field) != 0
    ]}
    doc.status = "needs_review" if (
        any(r.issues for r in doc.invoices) or (doc.metadata_json or {}).get("warnings")
        or any(r.source.get("warnings") for r in doc.invoices)
    ) else "completed"
    doc.search_text = build_search_text(doc.filename, doc.extracted_text, [r.data for r in doc.invoices])
    doc.search_revision += 1
    doc.index_status, doc.index_error = "queued", None
    refresh_chunks(db, doc)
    revision = doc.search_revision
    event(db, doc_id, "corrected", invoice_id=invoice_id, reviewer=body.reviewer,
          before=before, after=record.data)
    db.commit()
    queue_index(doc_id, revision)
    return {"id": invoice_id, "data": record.data, "status": doc.status, "revision": revision,
            "validation_errors": [issue.model_dump() for issue in issues]}
