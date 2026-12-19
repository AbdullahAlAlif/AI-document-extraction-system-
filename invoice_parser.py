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
    for row in columns(text):
        for i, cell in enumerate(row):
            if re.fullmatch(r"(?i)(?:" + pattern + r")(?:\s*\([^)]*\))?\s*[:=]?", cell):
                if i + 1 < len(row) and not is_label(row[i + 1]):
                    return row[i + 1]
                continue
            match = re.match(r"(?i)^(?:" + pattern + r")(?:\s*\([^)]*\))?\s*[:=]?\s+(.+)$", cell)
            if match:
                return match.group(1).strip()
    return None


def columns(text: str) -> list[list[str]]:
    # PDF text extraction separates visual columns with multiple spaces.
    return [[cell.strip() for cell in re.split(r"[ \t]{2,}", line.strip()) if cell.strip()]
            for line in text.splitlines() if line.strip()]


def is_label(value: str) -> bool:
    return any(re.fullmatch(r"(?i)(?:" + p + r")(?:\s*\([^)]*\))?\s*[:=]?", value)
               for p in LABELS.values()) or value.upper() in {"INVOICE", "INVOICE DETAILS", "BILL TO"}


def layout_names(text: str) -> tuple[str | None, str | None]:
    rows = columns(text)
    supplier = customer = None
    for i, row in enumerate(rows[:12]):
        if any(re.fullmatch(r"(?i)invoice", cell) for cell in row):
            first = row[0]
            if first.upper() != "INVOICE" and not is_label(first) and not re.search(r"\d|@", first):
                supplier = first
            elif i and len(rows[0]) == 1:
                first = rows[0][0]
                if not is_label(first) and not re.search(r"\d|@", first):
                    supplier = first
        if row[0].casefold() == "bill to" and i + 1 < len(rows):
            candidate = rows[i + 1][0]
            if not is_label(candidate) and not re.search(r"\d|@", candidate):
                customer = candidate
    return supplier, customer


def layout_items(text: str) -> list[LineItem]:
    rows = columns(text)
    items = []
    active = False
    for row in rows:
        joined = " ".join(row).casefold()
        if ("description" in joined or "item" in joined) and "qty" in joined and "amount" in joined:
            active = True
            continue
        if not active:
            continue
        if re.match(r"(?i)^(?:sub\s*total|total|sales\s*tax|tax|amount\s*due)\b", row[0]):
            active = False
            continue
        if len(row) != 4:
            continue
        description, qty, price, amount = row
        values = [parse_money(v) for v in (qty, price, amount)]
        if all(v is not None for v in values) and values[0] > 0:
            items.append(LineItem(description=description, quantity=values[0],
                                  unit_price=values[1], amount=values[2]))
    return items


def parse_invoice(text: str) -> Invoice:
    fields = {name: labeled(text, pattern) for name, pattern in LABELS.items()}
    supplier, customer = layout_names(text)
    if not fields["supplier_name"]:
        fields["supplier_name"] = supplier
    if not fields["customer_name"] or is_label(fields["customer_name"]):
        fields["customer_name"] = customer
    for name in ("subtotal", "tax", "total", "discount", "charges"):
        fields[name] = parse_money(fields[name])
    fields["invoice_date"] = parse_date(fields["invoice_date"])
    currency = fields["currency"]
    fields["currency"] = currency.upper() if currency and re.fullmatch(r"[A-Za-z]{3}", currency) else None
    # A dollar sign alone is ambiguous. A US state and ZIP in the address
    # provide additional evidence for the currency used on this invoice.
    if not fields["currency"] and "$" in text and re.search(
        r"\b(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\s+\d{5}(?:-\d{4})?\b", text):
        fields["currency"] = "USD"
    # Explicit pipe-delimited line items are supported without guessing table columns.
    lines = []
    for row in text.splitlines():
        match = re.match(r"(?i)^\s*(?:item|line item)\s*:\s*(.+)$", row)
        if match:
            parts = [p.strip() for p in match.group(1).split("|")]
            if len(parts) == 4:
                lines.append(LineItem(description=parts[0] or None, quantity=parse_money(parts[1]),
                                      unit_price=parse_money(parts[2]), amount=parse_money(parts[3])))
    return Invoice(**fields, line_items=lines or layout_items(text))


def missing_fields(invoice: Invoice) -> list[str]:
    return [name for name in REQUIRED if getattr(invoice, name) is None or getattr(invoice, name) == []]
