"""Generate synthetic, non-sensitive files for manual testing."""
from pathlib import Path

import pymupdf
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

out = Path(__file__).resolve().parent / "generated"
out.mkdir(exist_ok=True)
text = """Invoice Number: INV-1001
Invoice Date: 2025-04-18
Supplier: ABC Ltd
Customer: XYZ Ltd
Currency: USD
Subtotal: 1000.00
Tax: 100.00
Total: 1100.00
Item: Laptop | 2 | 500.00 | 1000.00
"""
with pymupdf.open() as pdf:
    page = pdf.new_page()
    page.insert_text((45, 60), text, fontsize=12)
    pdf.save(out / "invoice.pdf")

image = Image.new("RGB", (1600, 900), "white")
try:
    font = ImageFont.truetype("arial.ttf", 48)
except OSError:
    font = ImageFont.load_default(size=48)
ImageDraw.Draw(image).multiline_text((60, 50), text, font=font, fill="black", spacing=12)
image.save(out / "scan.png")
image.save(out / "scan.tiff")

headers = ["Invoice Number", "Invoice Date", "Supplier", "Customer", "Currency",
           "Subtotal", "Tax", "Total", "Description", "Quantity", "Unit Price", "Amount"]
row = ["INV-1001", "2025-04-18", "ABC Ltd", "XYZ Ltd", "USD", "1000.00", "100.00",
       "1100.00", "Laptop", "2", "500.00", "1000.00"]
book = Workbook()
book.active.title = "Invoices"
book.active.append(headers)
book.active.append(row)
book.create_sheet("Archive").append(headers)
book.save(out / "invoices.xlsx")

import csv

with (out / "invoices.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerows([headers, row])
(out / "broken.pdf").write_bytes(b"not a PDF")
print(f"Demo files written to {out}")
