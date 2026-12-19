"""Opt-in model smoke test. Downloads the local model on first use."""
import os

import pytest

from search_index import DIMENSIONS, embed_passages, embed_query

pytestmark = pytest.mark.skipif(os.getenv("RUN_EMBEDDING_TESTS") != "1",
                                reason="Set RUN_EMBEDDING_TESTS=1 to load the embedding model")


def test_real_local_embeddings():
    query = embed_query("laptop purchase invoice")
    relevant, unrelated = embed_passages(["Invoice for a notebook laptop computer",
                                         "Rainfall and wind forecasts for coastal weather"])
    assert len(query) == len(relevant) == len(unrelated) == DIMENSIONS
    similarity = lambda a, b: sum(x*y for x, y in zip(a, b))
    assert similarity(query, relevant) > similarity(query, unrelated)


def test_real_index_and_search(tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    import search_index
    from database import Base, make_engine
    from models import Document, InvoiceRecord
    from search_service import semantic_documents

    engine = make_engine(f"sqlite:///{(tmp_path / 'real.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(search_index, "SessionLocal", factory)
    with factory.begin() as db:
        for id_, text in [("laptop", "Invoice for a notebook laptop computer"),
                          ("weather", "Rainfall and wind forecasts for coastal weather")]:
            doc = Document(id=id_, filename=id_ + ".pdf", storage_name=id_ + ".pdf",
                           status="completed", extracted_text=text, search_revision=1, index_status="queued")
            db.add(doc)
    search_index.index_document_data("laptop", 1)
    search_index.index_document_data("weather", 1)
    with factory() as db:
        results = semantic_documents(db, embed_query("laptop purchase invoice"), limit=2)
        assert results[0]["id"] == "laptop"
    engine.dispose()
