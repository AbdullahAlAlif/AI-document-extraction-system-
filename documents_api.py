"""Durable upload, status and retry endpoints."""
import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import MAX_UPLOAD_BYTES, UPLOAD_DIR
from database import SessionLocal
from extraction import DOCUMENT_EXT
from jobs import enqueue, event, mark_failed
from models import Document, new_id

router = APIRouter(prefix="/documents", tags=["documents"])


def get_db():
    with SessionLocal() as session:
        yield session


def save_upload(file: UploadFile) -> tuple[str, str]:
    name = (file.filename or "upload").replace("\\", "/").split("/")[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in DOCUMENT_EXT:
        raise HTTPException(415, f"Unsupported file type: {suffix}")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    storage_name = f"{uuid4()}{suffix}"
    path = UPLOAD_DIR / storage_name
    size = 0
    try:
        with path.open("xb") as stream:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Upload exceeds configured size limit")
                stream.write(chunk)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return name, storage_name


def dispatch(doc_id: str, token: str):
    try:
        enqueue(doc_id, token)
    except Exception:
        mark_failed(doc_id, token, "Could not publish job to the broker; reprocess to retry")


@router.post("/upload", status_code=202)
def upload(files: list[UploadFile], db: Session = Depends(get_db)):
    entries = []
    for file in files:
        try:
            name, storage_name = save_upload(file)
        except HTTPException as exc:
            entries.append({"file": file.filename, "status": "rejected", "error": exc.detail})
            continue
        doc_id, token = new_id(), new_id()
        try:
            doc = Document(id=doc_id, filename=name, storage_name=storage_name, run_token=token, status="queued")
            db.add(doc)
            db.flush()
            event(db, doc_id, "queued")
            db.commit()
        except Exception:
            db.rollback()
            (UPLOAD_DIR / storage_name).unlink(missing_ok=True)
            raise
        dispatch(doc_id, token)
        db.refresh(doc)
        entries.append({"id": doc_id, "file": name, "status": doc.status})
    return {"documents": entries}


def find_doc(db: Session, doc_id: str, lock: bool = False) -> Document:
    stmt = select(Document).where(Document.id == doc_id)
    doc = db.scalar(stmt.with_for_update() if lock else stmt)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("/{doc_id}/status")
def status(doc_id: str, db: Session = Depends(get_db)):
    doc = find_doc(db, doc_id)
    return {"id": doc.id, "filename": doc.filename, "status": doc.status,
            "error": doc.error, "updated_at": doc.updated_at, "revision": doc.search_revision,
            "index_status": doc.index_status, "index_error": doc.index_error}


@router.get("/{doc_id}")
def result(doc_id: str, db: Session = Depends(get_db)):
    doc = find_doc(db, doc_id)
    return {
        "id": doc.id, "filename": doc.filename, "status": doc.status, "error": doc.error,
        "metadata": doc.metadata_json, "extracted_text": doc.extracted_text,
        "revision": doc.search_revision, "index_status": doc.index_status, "index_error": doc.index_error,
        "invoices": [{"id": r.id, "data": r.data, "source": r.source,
                      "validation_errors": [{"rule": i.rule, "field": i.field, "message": i.message}
                                            for i in r.issues]} for r in doc.invoices],
        "history": [{"event": h.event, "details": h.details, "created_at": h.created_at} for h in doc.history],
    }


@router.post("/{doc_id}/reprocess", status_code=202)
def reprocess(doc_id: str, db: Session = Depends(get_db)):
    # A new token invalidates any older in-flight result.
    doc = find_doc(db, doc_id, lock=True)
    token = new_id()
    doc.run_token, doc.status, doc.error = token, "queued", None
    doc.search_revision += 1
    doc.index_status, doc.index_error = "pending", None
    event(db, doc_id, "requeued")
    db.commit()
    dispatch(doc_id, token)
    db.refresh(doc)
    return {"id": doc.id, "status": doc.status}


@router.get("/{doc_id}/file")
def original_file(doc_id: str, db: Session = Depends(get_db)):
    doc = find_doc(db, doc_id)
    path = (UPLOAD_DIR / doc.storage_name).resolve()
    if path.parent != UPLOAD_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "Original file not found")
    inline = path.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"}
    return FileResponse(path, filename=doc.filename, content_disposition_type="inline" if inline else "attachment")
