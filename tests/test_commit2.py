from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

import documents_api
import jobs
import search_index
from database import Base, make_engine
from main import app
from models import Document, new_id
from schemas import Invoice, LineItem
from validation import identity, tolerance, validate_invoice

TEXT = """Invoice Number: INV-1001
Invoice Date: 2025-04-18
Supplier: ABC Ltd
Customer: XYZ Ltd
Currency: USD
Subtotal: 1000.00
Tax: 100.00
Total: 1100.00
Item: Laptop | 2 | 500.00 | 1000.00
"""


@pytest.fixture
def db(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(jobs, "SessionLocal", factory)
    monkeypatch.setattr(search_index, "SessionLocal", factory)
    monkeypatch.setattr(jobs, "queue_index", lambda *args: None)
    monkeypatch.setattr(documents_api, "SessionLocal", factory)
    monkeypatch.setattr(jobs, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", tmp_path)
    yield factory
    engine.dispose()


def invoice(**overrides):
    fields = dict(invoice_number="INV-1", invoice_date="2025-04-18", supplier_name="ABC",
                  customer_name="XYZ", currency="USD", subtotal="100.00", tax="10.00", total="110.00",
                  line_items=[LineItem(description="Item", quantity="2", unit_price="50", amount="100")])
    fields.update(overrides)
    return Invoice(**fields)


def test_validation_rules():
    assert validate_invoice(invoice()) == []
    issues = validate_invoice(invoice(total="120", subtotal="99", tax="10",
                                     line_items=[LineItem(description="Item", quantity="2",
                                                          unit_price="50", amount="90")]), duplicate=True)
    assert {x.rule for x in issues} >= {"line_mismatch", "subtotal_mismatch", "total_mismatch", "duplicate_invoice"}
    assert "missing_field" in {x.rule for x in validate_invoice(Invoice())}
    assert "invalid_number" in {x.rule for x in validate_invoice(invoice(total="-1"))}
    assert validate_invoice(invoice(total="105", discount="7", charges="2")) == []
    assert tolerance("JPY") == Decimal("1")
    assert tolerance("BHD") == Decimal("0.001")
    assert identity(invoice(supplier_name="  ABC   Ltd ")) == ("abc ltd", "inv-1")


def add_doc(db, folder, filename="a.csv", content=None):
    doc_id, token, name = new_id(), new_id(), new_id() + ".csv"
    (folder / name).write_text(content or (
        "Invoice Number,Invoice Date,Supplier,Customer,Currency,Subtotal,Tax,Total,Description,Quantity,Unit Price,Amount\n"
        "INV-1,2025-04-18,ABC,XYZ,USD,100,10,110,Item,2,50,100\n"), encoding="utf-8")
    with db.begin() as session:
        session.add(Document(id=doc_id, run_token=token, filename=filename, storage_name=name, status="queued"))
        jobs.event(session, doc_id, "queued")
    return doc_id, token


def test_persistence_duplicates_and_stale_jobs(db, tmp_path):
    first, t1 = add_doc(db, tmp_path)
    second, t2 = add_doc(db, tmp_path)
    assert jobs.run_document(first, t1) == "completed"
    assert jobs.run_document(first, t1) == "stale_or_already_claimed"
    assert jobs.run_document(second, t2) == "needs_review"
    with db() as session:
        doc = session.get(Document, second)
        assert "INV-1" in doc.extracted_text
        assert any(i.rule == "duplicate_invoice" for i in doc.invoices[0].issues)
        assert [h.event for h in doc.history] == ["queued", "processing", "needs_review"]
    with db.begin() as session:
        doc = session.get(Document, second)
        doc.run_token, doc.status = new_id(), "queued"
        new_token = doc.run_token
    assert jobs.run_document(second, t2) == "stale_or_already_claimed"
    assert jobs.run_document(second, new_token) == "needs_review"
    with db() as session:
        assert len(session.get(Document, second).invoices) == 1


def test_failed_job(db, tmp_path):
    doc_id, token = add_doc(db, tmp_path, content="bad,headers\n1,2\n")
    assert jobs.run_document(doc_id, token) == "failed"
    with db() as session:
        doc = session.get(Document, doc_id)
        assert doc.status == "failed"
        assert doc.error
        assert doc.history[-1].event == "failed"


def test_async_api_and_reprocess(db, tmp_path, monkeypatch):
    queued = []
    monkeypatch.setattr(documents_api, "enqueue", lambda doc_id, token: queued.append((doc_id, token)))
    data = (b"Invoice Number,Invoice Date,Supplier,Customer,Currency,Subtotal,Tax,Total,Description,Quantity,Unit Price,Amount\n"
            b"INV-1,2025-04-18,ABC,XYZ,USD,100,10,110,Item,2,50,100\n")
    with TestClient(app) as client:
        response = client.post("/documents/upload", files=[("files", ("a.csv", data)), ("files", ("bad.exe", b"x"))])
        assert response.status_code == 202
        entries = response.json()["documents"]
        assert entries[0]["status"] == "queued"
        assert entries[1]["status"] == "rejected"
        doc_id, token = queued[0]
        assert client.get(f"/documents/{doc_id}/status").json()["status"] == "queued"
        assert jobs.run_document(doc_id, token) == "completed"
        response = client.get(f"/documents/{doc_id}")
        assert response.json()["invoices"][0]["data"]["total"] == "110"
        assert response.json()["extracted_text"]
        assert client.post(f"/documents/{doc_id}/reprocess").status_code == 202
        assert len(queued) == 2 and queued[1][1] != token
        assert jobs.run_document(doc_id, token) == "stale_or_already_claimed"
        assert jobs.run_document(*queued[1]) == "completed"
        assert client.get("/documents/no-such-id/status").status_code == 404


def test_broker_failure_is_visible(db, monkeypatch):
    def fail(*args):
        raise ConnectionError("offline")
    monkeypatch.setattr(documents_api, "enqueue", fail)
    with TestClient(app) as client:
        response = client.post("/documents/upload", files={"files": ("a.csv", b"Invoice Number,Total\nA,2\n")})
        entry = response.json()["documents"][0]
        assert entry["status"] == "failed"
        assert "broker" in client.get(f"/documents/{entry['id']}/status").json()["error"]


def test_celery_task_eager(db, tmp_path):
    from tasks import process_document
    doc_id, token = add_doc(db, tmp_path)
    result = process_document.apply(args=[doc_id, token], throw=True)
    assert result.get() == "completed"
