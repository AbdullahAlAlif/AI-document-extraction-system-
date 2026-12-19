from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from documents_api import find_doc, get_db
from search_index import embed_query, queue_index, refresh_chunks
from search_service import keyword_documents, semantic_documents

router = APIRouter(tags=["search"])
Status = Literal["queued", "processing", "completed", "needs_review", "failed"]


class SemanticQuery(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    status: Status | None = None
    supplier: str | None = Field(default=None, max_length=200)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    date_from: date | None = None
    date_to: date | None = None
    limit: int = Field(default=20, ge=1, le=100)


def check_dates(date_from, date_to):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must be on or before date_to")


@router.get("/documents")
def list_documents(status: Status | None = None, supplier: str | None = Query(None, max_length=200),
                   currency: str | None = Query(None, min_length=3, max_length=3),
                   date_from: date | None = None, date_to: date | None = None,
                   limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                   db: Session = Depends(get_db)):
    check_dates(date_from, date_to)
    return {"documents": keyword_documents(db, status=status, supplier=supplier, currency=currency,
                                            date_from=date_from, date_to=date_to, limit=limit, offset=offset)}


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=500), status: Status | None = None,
           supplier: str | None = Query(None, max_length=200), currency: str | None = Query(None, min_length=3, max_length=3),
           date_from: date | None = None, date_to: date | None = None,
           limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
           db: Session = Depends(get_db)):
    check_dates(date_from, date_to)
    if not q.strip():
        raise HTTPException(422, "Query cannot be blank")
    return {"documents": keyword_documents(db, q.strip(), status=status, supplier=supplier, currency=currency,
                                            date_from=date_from, date_to=date_to, limit=limit, offset=offset)}


@router.post("/search/semantic")
def semantic_search(body: SemanticQuery, db: Session = Depends(get_db)):
    check_dates(body.date_from, body.date_to)
    if not body.query.strip():
        raise HTTPException(422, "Query cannot be blank")
    try:
        vector = embed_query(body.query)
    except Exception as exc:
        raise HTTPException(503, "Embedding model unavailable; check model download and cache") from exc
    filters = body.model_dump(exclude={"query", "limit"})
    return {"documents": semantic_documents(db, vector, limit=body.limit, **filters)}


@router.post("/documents/{doc_id}/reindex", status_code=202)
def reindex_document(doc_id: str, db: Session = Depends(get_db)):
    doc = find_doc(db, doc_id, lock=True)
    if doc.status not in {"completed", "needs_review"}:
        raise HTTPException(409, "Wait for processing to finish before indexing")
    doc.search_revision += 1
    doc.index_status, doc.index_error = "queued", None
    refresh_chunks(db, doc)
    revision = doc.search_revision
    db.commit()
    queue_index(doc_id, revision)
    db.refresh(doc)
    return {"id": doc_id, "revision": revision, "index_status": doc.index_status}
