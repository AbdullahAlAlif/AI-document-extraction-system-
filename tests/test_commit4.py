from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import documents_api
from database import Base, make_engine
from main import app
from models import Document


def test_dashboard_and_original_file(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{(tmp_path / 'dashboard.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(documents_api, "SessionLocal", factory)
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", tmp_path / "uploads")
    documents_api.UPLOAD_DIR.mkdir()
    (documents_api.UPLOAD_DIR / "original.pdf").write_bytes(b"%PDF-test")
    (tmp_path / "outside.pdf").write_bytes(b"private")
    with factory.begin() as db:
        db.add_all([
            Document(id="one", filename="invoice.pdf", storage_name="original.pdf", status="completed"),
            Document(id="two", filename="bad.pdf", storage_name="../outside.pdf", status="needs_review"),
            Document(id="three", filename="missing.pdf", storage_name="missing.pdf", status="needs_review"),
        ])
    try:
        with TestClient(app) as client:
            assert client.get("/dashboard/summary").json() == {
                "total": 3, "statuses": {"completed": 1, "needs_review": 2}}
            response = client.get("/documents/one/file")
            assert response.content == b"%PDF-test"
            assert response.headers["content-disposition"].startswith("inline")
            assert client.get("/documents/two/file").status_code == 404
            assert client.get("/documents/three/file").status_code == 404
            assert client.get("/documents/unknown/file").status_code == 404
    finally:
        engine.dispose()
