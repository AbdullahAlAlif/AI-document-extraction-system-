"""Read tabular invoices from CSV, XLSX and legacy XLS files."""
import csv
import re
from pathlib import Path
from typing import Iterator

from schemas import ExtractedInvoice, Invoice, LineItem

ALIASES = {
    "invoice_number": ("invoice number", "invoice no", "invoice id", "inv no", "invoice #"),
    "invoice_date": ("invoice date", "date"),
    "supplier_name": ("supplier", "supplier name", "vendor", "vendor name"),
    "customer_name": ("customer", "customer name", "buyer", "bill to"),
    "subtotal": ("subtotal", "sub total"),
    "tax": ("tax", "tax amount", "vat"),
    "total": ("total", "total amount", "grand total"),
    "discount": ("discount", "discount amount"),
    "charges": ("charges", "additional charges", "shipping"),
    "currency": ("currency", "currency code"),
    "description": ("description", "item", "item description"),
    "quantity": ("quantity", "qty"),
    "unit_price": ("unit price", "price"),
    "amount": ("amount", "line amount", "line total"),
}


def key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


LOOKUP = {key(alias): field for field, aliases in ALIASES.items() for alias in aliases}


def sheets(path: Path) -> Iterator[tuple[str, object]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield "CSV", csv.reader(stream)
    else:
        import pandas as pd

        engine = "openpyxl" if path.suffix.lower() == ".xlsx" else "xlrd"
        with pd.ExcelFile(path, engine=engine) as book:
            for name in book.sheet_names:
                frame = pd.read_excel(book, sheet_name=name, header=None, dtype=str, keep_default_na=False)
                yield name, frame.itertuples(index=False, name=None)


def extract_sheets(path: Path, text_sink=None) -> tuple[list[ExtractedInvoice], list[str]]:
    from invoice_parser import parse_date, parse_money

    results, warnings = [], []
    for name, rows in sheets(path):
        headers = None
        groups = {}
        for row_num, row in enumerate(rows, 1):
            if text_sink:
                text_sink(f"[{name} row {row_num}] " + " | ".join(str(v) for v in row))
            if headers is None:
                candidate = [LOOKUP.get(key(v)) for v in row]
                if "invoice_number" in candidate and sum(v is not None for v in candidate) >= 2:
                    headers = candidate
                continue
            values = {h: str(v).strip() for h, v in zip(headers, row)
                      if h and v is not None and str(v).strip() and str(v).lower() != "nan"}
            if not values:
                continue
            number = values.get("invoice_number")
            if not number:
                warnings.append(f"{name} row {row_num}: missing invoice number; row skipped")
                continue
            group_key = (values.get("supplier_name"), number)
            if group_key not in groups:
                fields, notes = {}, []
                for field in ("invoice_number", "supplier_name", "customer_name", "currency"):
                    if field in values:
                        fields[field] = values[field]
                if "invoice_date" in values:
                    fields["invoice_date"] = parse_date(values["invoice_date"])
                    if fields["invoice_date"] is None:
                        notes.append("Unrecognized invoice date")
                for field in ("subtotal", "tax", "total", "discount", "charges"):
                    if field in values:
                        fields[field] = parse_money(values[field])
                        if fields[field] is None:
                            notes.append(f"Invalid {field}")
                groups[group_key] = ExtractedInvoice(data=Invoice(**fields), source_sheet=name,
                                                   parsing="spreadsheet", warnings=notes)
            item = groups[group_key]
            item.source_rows.append(row_num)
            line = {f: parse_money(values.get(f)) for f in ("quantity", "unit_price", "amount")}
            if values.get("description") or any(v is not None for v in line.values()):
                item.data.line_items.append(LineItem(description=values.get("description"), **line))
        if headers is None:
            warnings.append(f"{name}: no recognizable invoice header row")
        results.extend(groups.values())
    return results, warnings
