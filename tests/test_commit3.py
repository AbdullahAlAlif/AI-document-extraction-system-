import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import corrections
import documents_api
import search_api
import search_index
from database import Base, make_engine
from main import app
from models import Document, InvoiceRecord
from schemas import Invoice
from verification import compare_invoice

VECTOR = [1.0] + [0.0] * 383
DATA = {
    "invoice_number": "INV-1", "invoice_date": "2025-04-18", "supplier_name": "ABC Ltd",
    "customer_name": "XYZ", "currency": "USD", "subtotal": "100.00", "tax": "10.00", "total": "110.00",
    "line_items": [{"description": "Laptop", "quantity": "2", "unit_price": "50", "amount": "100"}],
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{(tmp_path / 'search.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(documents_api, "SessionLocal", factory)
    monkeypatch.setattr(search_index, "SessionLocal", factory)
    monkeypatch.setattr(corrections, "queue_index", lambda *args: None)
    monkeypatch.setattr(search_index, "embed_passages", lambda texts: [VECTOR for _ in texts])
    monkeypatch.setattr(search_api, "embed_query", lambda text: VECTOR)
    with factory.begin() as db:
        for id_, filename, supplier, total in [
            ("left", "invoice.pdf", "ABC Ltd", "110.00"),
            ("right", "invoices.xlsx", "ABC Ltd", "115.00"),
            ("other", "other.pdf", "Other Co", "110.00"),
        ]:
            data = {**DATA, "supplier_name": supplier, "total": total}
            doc = Document(id=id_, filename=filename, storage_name=id_ + ".file", status="completed",
                           extracted_text="--- Page 1 ---\nLaptop invoice " + supplier,
                           search_revision=1, index_status="queued",
                           search_text=search_index.build_search_text(filename, "Laptop invoice", [data]))
            doc.invoices.append(InvoiceRecord(id=id_ + "-inv", data=data, source={}))
            db.add(doc)
    yield factory
    engine.dispose()


def test_search_filters_and_indexing(env):
    assert search_index.index_document_data("left", 1) == "ready"
    assert search_index.index_document_data("right", 1) == "ready"
    assert search_index.index_document_data("left", 0) == "stale_or_ready"
    with TestClient(app) as client:
        response = client.get("/search", params={"q": "Laptop", "supplier": "ABC", "currency": "USD"})
        assert {x["id"] for x in response.json()["documents"]} == {"left", "right"}
        assert len(client.get("/documents", params={"date_from": "2025-05-01"}).json()["documents"]) == 0
        assert client.get("/documents", params={"date_from": "2025-05-01", "date_to": "2025-04-01"}).status_code == 422
        response = client.post("/search/semantic", json={"query": "computer purchase", "supplier": "ABC"})
        assert {x["id"] for x in response.json()["documents"]} == {"left", "right"}
        assert all(x["score"] == 1 for x in response.json()["documents"])


def test_correction_revalidates_and_invalidates_index(env):
    search_index.index_document_data("left", 1)
    with TestClient(app) as client:
        response = client.patch("/documents/left/invoices/left-inv", json={
            "expected_revision": 1, "changes": {"total": "125.00"}, "reviewer": "Reviewer"})
        assert response.status_code == 200
        assert "total_mismatch" in {x["rule"] for x in response.json()["validation_errors"]}
        assert response.json()["status"] == "needs_review"
        assert client.patch("/documents/left/invoices/left-inv", json={
            "expected_revision": 1, "changes": {"total": "110"}}).status_code == 409
        assert client.patch("/documents/left/invoices/left-inv", json={
            "expected_revision": 2, "changes": {"unknown": "x"}}).status_code == 422
        response = client.patch("/documents/left/invoices/left-inv", json={
            "expected_revision": 2, "changes": {"total": "110.00"}})
        assert response.json()["status"] == "completed"
        doc = client.get("/documents/left").json()
        assert doc["history"][-1]["event"] == "corrected"
        assert doc["index_status"] == "queued"
        assert search_index.index_document_data("left", 1) == "stale_or_ready"
        assert search_index.index_document_data("left", 3) == "ready"


def test_verification_and_persistence(env):
    with TestClient(app) as client:
        response = client.post("/verify", json={"left_document_id": "left", "right_document_id": "right"})
        assert response.status_code == 201
        result = response.json()["result"]
        assert result["match"] is False
        assert result["invoices"][0]["differences"][0]["field"] == "total"
        assert client.get("/verify/" + response.json()["id"]).json()["result"] == result
        unmatched = client.post("/verify", json={"left_document_id": "left", "right_document_id": "other"})
        assert all(x["status"] == "unmatched" for x in unmatched.json()["result"]["invoices"])
        assert client.post("/verify", json={"left_document_id": "left", "right_document_id": "left"}).status_code == 422


def test_comparison_handles_uncertainty_and_reordered_lines():
    a = Invoice.model_validate(DATA)
    b = Invoice.model_validate(DATA)
    assert compare_invoice(a, b)["status"] == "matched"
    b.currency = "EUR"
    assert any(x["reason"] == "currency_unconfirmed" for x in compare_invoice(a, b)["differences"])
    b = Invoice.model_validate({**DATA, "line_items": DATA["line_items"] * 2})
    assert any(x["reason"] == "ambiguous" for x in compare_invoice(a, b)["differences"])
    b = Invoice.model_validate({**DATA, "tax": None})
    assert any(x["field"] == "tax" and x["reason"] == "missing" for x in compare_invoice(a, b)["differences"])


def test_chunk_page_references_and_embedding_failure(env, monkeypatch):
    parts = list(search_index.chunks("--- Page 3 ---\n" + "a" * 1500, [], size=1000, overlap=100))
    assert len(parts) == 2 and all(p["page"] == 3 for p in parts)
    def fail(text):
        raise RuntimeError("offline")
    monkeypatch.setattr(search_api, "embed_query", fail)
    with TestClient(app) as client:
        assert client.post("/search/semantic", json={"query": "laptop"}).status_code == 503


def test_pdf_to_spreadsheet_comparison(tmp_path):
    import pymupdf
    from types import SimpleNamespace
    from pipeline import process_file
    from verification import compare_documents

    pdf = tmp_path / "invoice.pdf"
    text = """Invoice Number: INV-1
Invoice Date: 2025-04-18
Supplier: ABC Ltd
Customer: XYZ
Currency: USD
Subtotal: 100.00
Tax: 10.00
Total: 110.00
Item: Laptop | 2 | 50 | 100
"""
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 50), text, fontsize=10)
        doc.save(pdf)
    csv = tmp_path / "invoice.csv"
    csv.write_text("Invoice Number,Invoice Date,Supplier,Customer,Currency,Subtotal,Tax,Total,Description,Quantity,Unit Price,Amount\n"
                   "INV-1,2025-04-18,ABC Ltd,XYZ,USD,100,10,110,Laptop,2,50,100\n", encoding="utf-8")
    def records(path):
        return [SimpleNamespace(id=path.stem, data=r.data.model_dump(mode="json")) for r in process_file(path).invoices]
    assert compare_documents(records(pdf), records(csv))["match"] is True


def test_reindex_endpoint_and_large_page_chunks(env, monkeypatch):
    queued = []
    monkeypatch.setattr(search_api, "queue_index", lambda *args: queued.append(args))
    with TestClient(app) as client:
        response = client.post("/documents/left/reindex")
        assert response.status_code == 202
        assert response.json()["revision"] == 2
        assert queued == [("left", 2)]
    parts = list(search_index.chunks("--- Page 9 ---\n" + "word " * 250000, []))
    assert len(parts) > 1000
    assert all(len(part["text"]) <= 1200 and part["page"] == 9 for part in parts)
