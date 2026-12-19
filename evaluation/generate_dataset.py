"""Generate synthetic documents from the labeled fixture manifest."""
import csv
import io
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook

LABELS = Path(__file__).with_name("labels.json")
HEADERS = ["Invoice Number", "Invoice Date", "Supplier", "Customer", "Currency", "Subtotal",
           "Tax", "Total", "Description", "Quantity", "Unit Price", "Amount"]


def invoice_text(data):
    item = data["line_items"][0]
    return "\n".join([
        f"Invoice Number: {data['invoice_number']}", f"Invoice Date: {data['invoice_date']}",
        f"Supplier: {data['supplier_name']}", f"Customer: {data['customer_name']}",
        f"Currency: {data['currency']}", f"Subtotal: {data['subtotal']}", f"Tax: {data['tax']}",
        f"Total: {data['total']}",
        f"Item: {item['description']} | {item['quantity']} | {item['unit_price']} | {item['amount']}",
    ])


def row(data):
    item = data["line_items"][0]
    return [data[k] for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name",
                              "currency", "subtotal", "tax", "total")] + [
        item[k] for k in ("description", "quantity", "unit_price", "amount")]


def image_for(text):
    image = Image.new("RGB", (1600, 900), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 38)
    except OSError:
        font = ImageFont.load_default(size=38)
    ImageDraw.Draw(image).multiline_text((50, 45), text, font=font, fill="black", spacing=12)
    return image


def generate(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    for case in labels:
        path, kind, data = folder / case["filename"], case["kind"], case["expected"]
        if kind == "corrupt":
            path.write_bytes(b"Deliberately corrupted PDF")
            continue
        text = invoice_text(data)
        if kind in {"pdf", "scan_pdf"}:
            with pymupdf.open() as doc:
                page = doc.new_page()
                if kind == "pdf":
                    page.insert_text((45, 60), text, fontsize=12)
                else:
                    buf = io.BytesIO()
                    image_for(text).save(buf, format="PNG")
                    page.insert_image(page.rect, stream=buf.getvalue())
                doc.save(path)
        elif kind in {"png", "jpg", "tiff"}:
            image_for(text).save(path)
        elif kind == "csv":
            with path.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows([HEADERS, row(data)])
        elif kind == "xlsx":
            book = Workbook()
            book.active.append(HEADERS)
            book.active.append(row(data))
            book.save(path)
        elif kind == "xls":
            import xlwt
            book = xlwt.Workbook()
            sheet = book.add_sheet("Invoices")
            for i, values in enumerate([HEADERS, row(data)]):
                for j, value in enumerate(values):
                    sheet.write(i, j, value)
            book.save(str(path))
    return labels
