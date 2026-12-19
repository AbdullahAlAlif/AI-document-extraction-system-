"""Database-backed job state and document processing."""
import hashlib
from pathlib import Path

from sqlalchemy import select, text, tuple_, update

from config import UPLOAD_DIR
from database import SessionLocal
from models import Document, InvoiceRecord, ProcessingEvent, ValidationErrorRecord
from pipeline import ExtractionError, process_file
from validation import identity, validate_invoice
from search_index import build_search_text, queue_index, refresh_chunks


def event(session, doc_id, name, **details):
    session.add(ProcessingEvent(document_id=doc_id, event=name, details=details))


def lock_id(key: tuple[str, str]) -> int:
    raw = "\0".join(key).encode("utf-8")
    return int.from_bytes(hashlib.blake2b(raw, digest_size=8).digest(), "big", signed=True)


def mark_failed(doc_id: str, token: str, message: str):
    with SessionLocal.begin() as session:
        doc = session.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if doc and doc.run_token == token and doc.status in {"queued", "processing"}:
            doc.status, doc.error = "failed", message[:1000]
            event(session, doc_id, "failed", error=doc.error)


def run_document(doc_id: str, token: str, resume: bool = False) -> str:
    with SessionLocal.begin() as session:
        allowed = ["queued", "processing"] if resume else ["queued"]
        claimed = session.execute(
            update(Document).where(Document.id == doc_id, Document.run_token == token,
                                   Document.status.in_(allowed))
            .values(status="processing", error=None)
        ).rowcount
        if not claimed:
            return "stale_or_already_claimed"
        doc = session.get(Document, doc_id)
        storage_name, filename = doc.storage_name, doc.filename
        event(session, doc_id, "processing", resumed=resume)

    parts = []
    try:
        result = process_file(UPLOAD_DIR / storage_name, filename, text_sink=parts.append)
    except ExtractionError as exc:
        mark_failed(doc_id, token, str(exc))
        return "failed"

    keys = {key for item in result.invoices if (key := identity(item.data))}
    with SessionLocal.begin() as session:
        doc = session.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if not doc or doc.run_token != token or doc.status != "processing":
            return "stale_or_already_claimed"
        # Serialize duplicate checks for each identity across PostgreSQL workers.
        if session.bind.dialect.name == "postgresql":
            for key in sorted(keys):
                session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id(key)})
        existing = set()
        if keys:
            rows = session.execute(select(InvoiceRecord.supplier_key, InvoiceRecord.number_key)
                                   .where(InvoiceRecord.document_id != doc_id,
                                          tuple_(InvoiceRecord.supplier_key, InvoiceRecord.number_key).in_(sorted(keys))))
            existing = set(rows)
        doc.invoices.clear()
        session.flush()
        has_issues = False
        for item in result.invoices:
            key = identity(item.data)
            issues = validate_invoice(item.data, duplicate=bool(key and key in existing))
            if key:
                existing.add(key)
            has_issues |= bool(issues or item.warnings)
            record = InvoiceRecord(
                supplier_key=key[0] if key else None, number_key=key[1] if key else None,
                data=item.data.model_dump(mode="json"),
                source=item.model_dump(mode="json", exclude={"data"}),
                issues=[ValidationErrorRecord(**issue.model_dump()) for issue in issues],
            )
            doc.invoices.append(record)
        doc.extracted_text = "\n\n".join(parts)
        doc.metadata_json = {"tools_used": result.tools_used, "warnings": result.warnings}
        doc.status = "needs_review" if has_issues or result.warnings else "completed"
        doc.error = None
        doc.search_text = build_search_text(doc.filename, doc.extracted_text, [r.data for r in doc.invoices])
        doc.search_revision += 1
        doc.index_status, doc.index_error = "queued", None
        refresh_chunks(session, doc)
        revision, status = doc.search_revision, doc.status
        event(session, doc_id, doc.status, invoices=len(result.invoices))
    queue_index(doc_id, revision)
    return status


def enqueue(doc_id: str, token: str):
    from tasks import process_document

    process_document.apply_async(args=[doc_id, token], task_id=token, retry=False)
