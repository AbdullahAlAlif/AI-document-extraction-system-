from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from documents_api import get_db
from models import Document, VerificationRun
from verification import compare_documents

router = APIRouter(tags=["verification"])


class VerifyRequest(BaseModel):
    left_document_id: str
    right_document_id: str


@router.post("/verify", status_code=201)
def verify(body: VerifyRequest, db: Session = Depends(get_db)):
    left_id, right_id = body.left_document_id, body.right_document_id
    if left_id == right_id:
        raise HTTPException(422, "Select two different documents")
    # Lock in a consistent order so corrections cannot change the comparison midway.
    docs = {d.id: d for d in db.scalars(select(Document).where(Document.id.in_([left_id, right_id]))
                                        .order_by(Document.id).with_for_update())}
    if len(docs) != 2:
        raise HTTPException(404, "Document not found")
    left, right = docs[left_id], docs[right_id]
    if left.status not in {"completed", "needs_review"} or right.status not in {"completed", "needs_review"}:
        raise HTTPException(409, "Both documents must finish processing")
    if Path(left.filename).suffix.lower() != ".pdf" or Path(right.filename).suffix.lower() not in {".pdf", ".xlsx", ".xls", ".csv"}:
        raise HTTPException(422, "Compare a PDF with a PDF or spreadsheet")
    result = compare_documents(left.invoices, right.invoices)
    result["revisions"] = {left.id: left.search_revision, right.id: right.search_revision}
    result["document_statuses"] = {left.id: left.status, right.id: right.status}
    run = VerificationRun(left_document_id=left_id, right_document_id=right_id, result=result)
    db.add(run)
    db.commit()
    return {"id": run.id, "result": result}


@router.get("/verify/{run_id}")
def get_verification(run_id: str, db: Session = Depends(get_db)):
    run = db.get(VerificationRun, run_id)
    if not run:
        raise HTTPException(404, "Verification not found")
    return {"id": run.id, "left_document_id": run.left_document_id,
            "right_document_id": run.right_document_id, "created_at": run.created_at, "result": run.result}
