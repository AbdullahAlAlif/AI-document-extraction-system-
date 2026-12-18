"""Conservative invoice rules. Missing values are left unset for review."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from schemas import Invoice, LineItem

REQUIRED = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
            "subtotal", "tax", "total", "currency", "line_items")

LABELS = {
    "invoice_number": r"invoice\s*(?:number|no\.?|#|id)",
    "invoice_date": r"invoice\s*date|date\s*of\s*invoice",
    "supplier_name": r"supplier(?:\s*name)?|vendor(?:\s*name)?|seller",
    "customer_name": r"customer(?:\s*name)?|bill\s*to|buyer",
    "subtotal": r"sub\s*total",
    "tax": r"(?:sales\s*)?tax(?:\s*amount)?|vat(?:\s*amount)?",
    "total": r"grand\s*total|total(?:\s*amount|\s*due)?|amount\s*due",
    "discount": r"discount(?:\s*amount)?",
    "charges": r"additional\s*charges|shipping(?:\s*charges)?",
    "currency": r"currency(?:\s*code)?",
}


def parse_money(value: str | None) -> Decimal | None:
    if not value:
        return None
    s = re.sub(r"(?i)\b(?:USD|EUR|GBP|BDT|INR|CAD|AUD)\b|[$€£৳₹]", "", value).strip()
    s = s.replace(" ", "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    if not re.fullmatch(r"[+-]?\d[\d,.]*", s):
        return None
    if "," in s and "." in s:
        # The rightmost separator is decimal only with 1–2 trailing digits.
        dec, other = (",", ".") if s.rfind(",") > s.rfind(".") else (".", ",")
        if len(s.rsplit(dec, 1)[1]) not in (1, 2):
            return None
        s = s.replace(other, "").replace(dec, ".")
    elif "," in s:
        if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+", s):
            s = s.replace(",", "")
        elif re.fullmatch(r"[+-]?\d+,\d{1,2}", s):
            s = s.replace(",", ".")
        else:
            return None
    elif s.count(".") > 1:
        return None
    try:
        amount = Decimal(s)
        return amount if amount.is_finite() else None
    except InvalidOperation:
        return None


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    s = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    # Slash dates with both components <= 12 are ambiguous.
    match = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)
    if match:
        a, b, year = map(int, match.groups())
        if a <= 12 and b <= 12:
            return None
        day, month = (a, b) if a > 12 else (b, a)
        try:
            return date(year, month, day)
        except ValueError:
            pass
    return None


def labeled(text: str, pattern: str) -> str | None:
    match = re.search(r"(?im)^[ \t]*(?:" + pattern + r")[ \t]*(?:[:=][ \t]*|[ \t]+)([^\r\n]+)", text)
    return match.group(1).strip() if match else None


def parse_invoice(text: str) -> Invoice:
    fields = {name: labeled(text, pattern) for name, pattern in LABELS.items()}
    for name in ("subtotal", "tax", "total", "discount", "charges"):
        fields[name] = parse_money(fields[name])
    fields["invoice_date"] = parse_date(fields["invoice_date"])
    currency = fields["currency"]
    fields["currency"] = currency.upper() if currency and re.fullmatch(r"[A-Za-z]{3}", currency) else None
    # Explicit pipe-delimited line items are supported without guessing table columns.
    lines = []
    for row in text.splitlines():
        match = re.match(r"(?i)^\s*(?:item|line item)\s*:\s*(.+)$", row)
        if match:
            parts = [p.strip() for p in match.group(1).split("|")]
            if len(parts) == 4:
                lines.append(LineItem(description=parts[0] or None, quantity=parse_money(parts[1]),
                                      unit_price=parse_money(parts[2]), amount=parse_money(parts[3])))
    return Invoice(**fields, line_items=lines)


def missing_fields(invoice: Invoice) -> list[str]:
    return [name for name in REQUIRED if getattr(invoice, name) is None or getattr(invoice, name) == []]
