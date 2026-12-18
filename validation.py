"""Deterministic invoice checks. All money calculations use Decimal."""
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel

from invoice_parser import missing_fields
from schemas import Invoice

ZERO_MINOR = {"JPY", "KRW", "VND", "CLP"}
THREE_MINOR = {"BHD", "KWD", "OMR", "JOD", "TND"}


class Issue(BaseModel):
    rule: str
    field: str
    message: str


def identity(invoice: Invoice) -> tuple[str, str] | None:
    def normalize(value):
        return " ".join(value.casefold().split()) if value else ""
    supplier, number = normalize(invoice.supplier_name), normalize(invoice.invoice_number)
    return (supplier, number) if supplier and number else None


def tolerance(currency: str | None) -> Decimal:
    currency = (currency or "").upper()
    return Decimal("1") if currency in ZERO_MINOR else Decimal("0.001") if currency in THREE_MINOR else Decimal("0.01")


def validate_invoice(invoice: Invoice, duplicate: bool = False) -> list[Issue]:
    issues = []
    def add(rule, field, message):
        issues.append(Issue(rule=rule, field=field, message=message))

    for field in missing_fields(invoice):
        add("missing_field", field, f"{field} is missing")
    if invoice.currency and not re.fullmatch(r"[A-Z]{3}", invoice.currency):
        add("invalid_currency", "currency", "Expected a three-letter uppercase currency code")
    eps = tolerance(invoice.currency)

    def numeric(value, field):
        if value is not None and (not value.is_finite() or value < 0):
            add("invalid_number", field, "Expected a finite, non-negative value")
            return False
        return value is not None

    for field in ("subtotal", "tax", "total", "discount", "charges"):
        numeric(getattr(invoice, field), field)
    for i, item in enumerate(invoice.line_items):
        prefix = f"line_items[{i}]"
        valid = [numeric(getattr(item, f), f"{prefix}.{f}") for f in ("quantity", "unit_price", "amount")]
        if not item.description:
            add("missing_field", f"{prefix}.description", "Line description is missing")
        if not all(valid):
            add("incomplete_line", prefix, "Quantity, unit price and amount are required for line checks")
        if all(valid) and abs(item.quantity * item.unit_price - item.amount) > eps:
            add("line_mismatch", f"{prefix}.amount", "Quantity times unit price differs from line amount")
    if (invoice.line_items and invoice.subtotal is not None and invoice.subtotal.is_finite()
            and all(x.amount is not None and x.amount.is_finite() for x in invoice.line_items)):
        if abs(sum((x.amount for x in invoice.line_items), Decimal(0)) - invoice.subtotal) > eps:
            add("subtotal_mismatch", "subtotal", "Line amounts do not match subtotal")
    if all(v is not None and v.is_finite() for v in (invoice.subtotal, invoice.tax, invoice.total)):
        expected = invoice.subtotal + invoice.tax - (invoice.discount or Decimal(0)) + (invoice.charges or Decimal(0))
        if abs(expected - invoice.total) > eps:
            add("total_mismatch", "total", "Subtotal plus tax, less discount, plus charges differs from total")
    if duplicate:
        add("duplicate_invoice", "invoice_number", "Another invoice has the same supplier and invoice number")
    return issues
