"""Local embeddings and document search indexing."""
import json
import math
import os
from functools import lru_cache
from threading import Lock

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import SessionLocal
from models import Document, DocumentChunk
from text_chunks import chunks

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
_model_lock = Lock()


@lru_cache(maxsize=1)
def embedding_model():
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=MODEL, threads=2, cache_dir=os.getenv("FASTEMBED_CACHE_PATH"))


def embed_passages(texts: list[str]) -> list[list[float]]:
    with _model_lock:
        vectors = [v.tolist() for v in embedding_model().passage_embed(texts, batch_size=32)]
    if any(len(v) != DIMENSIONS or not all(math.isfinite(x) for x in v) for v in vectors):
        raise ValueError("Invalid embedding")
    return vectors


def embed_query(query: str) -> list[float]:
    with _model_lock:
        vector = next(iter(embedding_model().query_embed(query))).tolist()
    if len(vector) != DIMENSIONS or not all(math.isfinite(x) for x in vector):
        raise ValueError("Invalid query embedding")
    return vector


def build_search_text(filename: str, extracted_text: str | None, invoices: list[dict]) -> str:
    structured = "\n".join(json.dumps(i, ensure_ascii=False) for i in invoices)
    return "\n".join(s for s in (filename, extracted_text, structured) if s).replace("\x00", "")


def refresh_chunks(session: Session, doc: Document):
    """Publish searchable text immediately, before embeddings are ready."""
    session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    parts = chunks(doc.extracted_text, [r.data for r in doc.invoices], filename=doc.filename)
    session.add_all(DocumentChunk(document_id=doc.id, revision=doc.search_revision, model=MODEL,
                                  embedding=None, **part) for part in parts)



def queue_index(doc_id: str, revision: int):
    try:
        from tasks import index_document
        index_document.apply_async(args=[doc_id, revision], retry=False)
    except Exception:
        fail_index(doc_id, revision, "Could not publish indexing job")


def fail_index(doc_id: str, revision: int, message: str):
    with SessionLocal.begin() as session:
        doc = session.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if doc and doc.search_revision == revision and doc.index_status != "ready":
            doc.index_status, doc.index_error = "failed", message[:1000]


def index_document_data(doc_id: str, revision: int) -> str:
    with SessionLocal.begin() as session:
        doc = session.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if not doc or doc.search_revision != revision or doc.index_status == "ready":
            return "stale_or_ready"
        doc.index_status, doc.index_error = "indexing", None
        parts = list(chunks(doc.extracted_text, [r.data for r in doc.invoices], filename=doc.filename))

    vectors = []
    # Bound inference batches for large documents.
    for start in range(0, len(parts), 64):
        vectors.extend(embed_passages([p["text"] for p in parts[start:start + 64]]))
    if len(vectors) != len(parts):
        raise ValueError("Embedding count mismatch")

    with SessionLocal.begin() as session:
        doc = session.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if not doc or doc.search_revision != revision:
            return "stale"
        session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
        session.add_all(DocumentChunk(document_id=doc_id, revision=revision, model=MODEL,
                                      embedding=vector, **part) for part, vector in zip(parts, vectors))
        doc.index_status, doc.index_error = "ready", None
    return "ready"
