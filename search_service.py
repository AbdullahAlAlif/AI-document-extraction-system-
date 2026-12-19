"""Keyword filters and vector similarity search."""
import math
import re

from sqlalchemy import exists, func, literal_column, select
from sqlalchemy.orm import Session

from models import Document, DocumentChunk, InvoiceRecord
from search_index import MODEL


def apply_filters(stmt, *, status=None, supplier=None, currency=None, date_from=None, date_to=None):
    if status:
        stmt = stmt.where(Document.status == status)
    conditions = []
    if supplier:
        conditions.append(InvoiceRecord.data["supplier_name"].as_string().icontains(supplier, autoescape=True))
    if currency:
        conditions.append(InvoiceRecord.data["currency"].as_string() == currency.upper())
    if date_from:
        conditions.append(InvoiceRecord.data["invoice_date"].as_string() >= date_from.isoformat())
    if date_to:
        conditions.append(InvoiceRecord.data["invoice_date"].as_string() <= date_to.isoformat())
    if conditions:
        stmt = stmt.where(exists(select(InvoiceRecord.id).where(InvoiceRecord.document_id == Document.id, *conditions)))
    return stmt


def snippet(text: str | None, query: str = "") -> str:
    text = text or ""
    words = re.findall(r"\w+", query.casefold())
    found = [text.casefold().find(word) for word in words if len(word) > 2]
    start = max(0, min((i for i in found if i >= 0), default=0) - 60)
    return text[start:start + 260]


def keyword_documents(db: Session, q: str | None = None, *, limit=20, offset=0, **filters):
    fields = (Document.id, Document.filename, Document.status, Document.index_status, Document.created_at)
    preview = func.substr(Document.search_text, 1, 500).label("preview")
    score = None
    if q and db.bind.dialect.name == "postgresql":
        config = literal_column("'simple'::regconfig")
        vector = func.to_tsvector(config, DocumentChunk.text)
        query = func.websearch_to_tsquery(config, q)
        matches = (DocumentChunk.document_id == Document.id,
                   DocumentChunk.revision == Document.search_revision, vector.op("@@")(query))
        rank = func.ts_rank(vector, query)
        score = (select(func.max(rank)).select_from(DocumentChunk).where(*matches)
                 .correlate(Document).scalar_subquery().label("rank"))
        preview = (select(DocumentChunk.text).where(*matches).order_by(rank.desc()).limit(1)
                   .correlate(Document).scalar_subquery().label("preview"))
        stmt = select(*fields, score, preview).where(score.is_not(None)).order_by(score.desc(), Document.id)
    elif q:
        stmt = (select(*fields, preview).where(Document.search_text.icontains(q, autoescape=True))
                .order_by(Document.id))
    else:
        stmt = select(*fields, preview).order_by(Document.created_at.desc(), Document.id)
    stmt = apply_filters(stmt, **filters).offset(offset).limit(limit)
    output = []
    for row in db.execute(stmt).mappings():
        output.append({"id": row["id"], "filename": row["filename"], "status": row["status"],
                       "index_status": row["index_status"], "created_at": row["created_at"],
                       "score": float(row["rank"]) if score is not None else None,
                       "snippet": snippet(row["preview"], q or "")})
    return output


def cosine_distance(a, b):
    denom = math.sqrt(sum(x*x for x in a) * sum(x*x for x in b))
    return 1 - sum(x*y for x, y in zip(a, b)) / denom if denom else 1


def semantic_documents(db: Session, vector: list[float], *, limit=20, **filters):
    # Avoid loading full extracted documents for each matching chunk.
    base = (select(DocumentChunk.text, DocumentChunk.page, DocumentChunk.kind,
                   Document.id, Document.filename, Document.status)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.index_status == "ready", DocumentChunk.revision == Document.search_revision,
                   DocumentChunk.model == MODEL, DocumentChunk.embedding.is_not(None)))
    base = apply_filters(base, **filters)
    if db.bind.dialect.name == "postgresql":
        distance = DocumentChunk.embedding.cosine_distance(vector).label("distance")
        candidates = db.execute(base.add_columns(distance).order_by(distance).limit(max(100, limit * 20))).all()
    else:
        candidates = [(*row[:6], cosine_distance(row[6], vector))
                      for row in db.execute(base.add_columns(DocumentChunk.embedding))]
        candidates.sort(key=lambda row: row[6])
    results, seen = [], set()
    for text, page, kind, doc_id, filename, status, distance in candidates:
        if doc_id in seen:
            continue
        seen.add(doc_id)
        results.append({"id": doc_id, "filename": filename, "status": status,
                        "score": 1 - float(distance), "snippet": snippet(text), "page": page, "kind": kind})
        if len(results) == limit:
            break
    return results
