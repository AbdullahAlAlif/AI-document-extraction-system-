import io
import shutil
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image, ImageDraw

import extraction
from invoice_parser import missing_fields, parse_date, parse_invoice, parse_money
from llm_parsing import enrich_invoice
from main import app
from pipeline import ExtractionError, UnsupportedFile, process_file
from schemas import Invoice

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


def test_rules_and_money():
    invoice = parse_invoice(TEXT)
    assert invoice.invoice_number == "INV-1001"
    assert invoice.total == Decimal("1100.00")
    assert invoice.line_items[0].quantity == 2
    assert not missing_fields(invoice)
    assert parse_money("1.234,56") == Decimal("1234.56")
    assert parse_money("abc") is None
    assert parse_date("03/04/2025") is None
    assert parse_date("18/04/2025").isoformat() == "2025-04-18"


def test_digital_multipage_pdf(tmp_path):
    path = tmp_path / "invoice.pdf"
    with pymupdf.open() as pdf:
        for _ in range(2):
            page = pdf.new_page()
            page.insert_text((40, 50), TEXT, fontsize=10)
        pdf.save(path)
    result = process_file(path)
    assert len(result.invoices) == 1
    assert result.invoices[0].source_pages == [1, 2]
    assert result.invoices[0].data.total == Decimal("1100.00")
    assert "pymupdf" in result.tools_used


def test_scanned_pdf_and_multiframe_tiff(tmp_path, monkeypatch):
    image = Image.new("RGB", (800, 600), "white")
    pdf_path = tmp_path / "scan.pdf"
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_image(page.rect, stream=buffer.getvalue())
        pdf.save(pdf_path)
    calls = []
    def fake_ocr(image, tools):
        calls.append(image.size)
        tools.add("tesseract")
        return TEXT
    monkeypatch.setattr(extraction, "ocr_image", fake_ocr)
    assert process_file(pdf_path).invoices[0].data.invoice_number == "INV-1001"
    tiff = tmp_path / "scan.tiff"
    image.save(tiff, save_all=True, append_images=[image])
    assert process_file(tiff).invoices[0].source_pages == [1, 2]
    assert len(calls) == 3


def test_ocr_retries_low_confidence(monkeypatch):
    replies = iter([("bad", 20), (TEXT, 90)])
    monkeypatch.setattr(extraction, "_ocr_once", lambda image: next(replies))
    tools = set()
    assert extraction.ocr_image(Image.new("RGB", (100, 100)), tools) == TEXT
    assert tools == {"tesseract"}


def test_real_ocr_when_installed(tmp_path, monkeypatch):
    import os
    if not (os.getenv("TESSERACT_CMD") or shutil.which("tesseract")):
        pytest.skip("Tesseract executable not installed or on PATH")
    image = Image.new("RGB", (1200, 500), "white")
    from PIL import ImageFont
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    ImageDraw.Draw(image).multiline_text((30, 30), TEXT, fill="black", font=font, spacing=8)
    path = tmp_path / "image.png"
    image.save(path)
    result = process_file(path)
    assert result.invoices[0].data.invoice_number == "INV-1001"


def test_csv_and_multiple_excel_sheets(tmp_path):
    headers = ["Invoice Number", "Invoice Date", "Supplier", "Total", "Currency"]
    row = ["INV-1", "2025-04-18", "ABC", "12.50", "USD"]
    csv = tmp_path / "a.csv"
    csv.write_text(",".join(headers) + "\n" + ",".join(row), encoding="utf-8")
    assert process_file(csv).invoices[0].data.total == Decimal("12.50")
    book = Workbook()
    book.active.title = "First"
    book.active.append(headers)
    book.active.append(row)
    sheet = book.create_sheet("Second")
    sheet.append(headers)
    sheet.append(["INV-2", *row[1:]])
    path = tmp_path / "a.xlsx"
    book.save(path)
    result = process_file(path)
    assert [x.source_sheet for x in result.invoices] == ["First", "Second"]


def test_legacy_xls(tmp_path):
    import xlwt
    book = xlwt.Workbook()
    sheet = book.add_sheet("Invoices")
    for r, row in enumerate([["Invoice Number", "Total"], ["INV-9", "25.00"]]):
        for c, value in enumerate(row):
            sheet.write(r, c, value)
    path = tmp_path / "a.xls"
    book.save(str(path))
    assert process_file(path).invoices[0].data.total == Decimal("25.00")


def test_corrupt_and_unsupported(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a pdf")
    with pytest.raises(ExtractionError):
        process_file(path)
    with pytest.raises(UnsupportedFile):
        process_file(tmp_path / "file.exe")


def test_ai_enrichment_is_opt_in_and_grounded(monkeypatch):
    from google import genai
    monkeypatch.setenv("ENABLE_GEMINI", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    response = SimpleNamespace(text='{"supplier_name":"ABC Ltd","total":"9999.00"}')
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: response), close=lambda: None)
    monkeypatch.setattr(genai, "Client", lambda **kw: client)
    result, used, _ = enrich_invoice("Supplier: ABC Ltd\nTotal: 10.00", Invoice())
    assert used and result.supplier_name == "ABC Ltd"
    assert result.total is None
    monkeypatch.delenv("ENABLE_GEMINI")
    assert enrich_invoice(TEXT, Invoice())[1] is False


def test_api_and_batch():
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    csv = b"Invoice Number,Total\nINV-1,12.50\n"
    response = client.post("/extract", files={"file": ("a.csv", csv, "text/csv")})
    assert response.status_code == 200
    assert response.json()["invoices"][0]["data"]["total"] == "12.50"
    assert client.post("/extract", files={"file": ("a.exe", b"x")}).status_code == 415
    assert client.post("/extract", files={"file": ("a.pdf", b"bad")}).status_code == 422
    response = client.post("/extract/batch", files=[
        ("files", ("same.csv", csv)), ("files", ("same.csv", csv)), ("files", ("bad.pdf", b"bad"))])
    assert response.json()["succeeded"] == 2
    assert response.json()["failed"] == 1


def test_pdf_api_and_password_protection(tmp_path):
    path = tmp_path / "encrypted.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 50), TEXT, fontsize=10)
        plain = pdf.tobytes()
        pdf.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 owner_pw="owner", user_pw="secret")
    with TestClient(app) as client:
        response = client.post("/extract", files={"file": ("invoice.pdf", plain)})
        assert response.status_code == 200
        assert response.json()["invoices"][0]["data"]["invoice_number"] == "INV-1001"
        response = client.post("/extract", files={"file": ("encrypted.pdf", path.read_bytes())})
        assert response.status_code == 422
        assert "Password-protected" in response.json()["detail"]
