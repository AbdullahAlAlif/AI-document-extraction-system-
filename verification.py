"""Compare persisted invoices using supplier and invoice number as the match key."""
from collections import defaultdict
from decimal import Decimal

from schemas import Invoice
from validation import identity, tolerance


def normalized(value):
    return " ".join(str(value).casefold().split()) if value is not None else None


def compare_invoice(left: Invoice, right: Invoice) -> dict:
    differences = []
    def diff(field, a, b, reason):
        differences.append({"field": field, "left": str(a) if a is not None else None,
                            "right": str(b) if b is not None else None, "reason": reason})
    for field in ("invoice_date", "customer_name", "currency"):
        a, b = getattr(left, field), getattr(right, field)
        if a is None or b is None:
            diff(field, a, b, "missing")
        elif normalized(a) != normalized(b):
            diff(field, a, b, "different")
    same_currency = bool(left.currency and right.currency and left.currency.upper() == right.currency.upper())
    eps = tolerance(left.currency)
    for field in ("subtotal", "tax", "total", "discount", "charges"):
        a, b = getattr(left, field), getattr(right, field)
        if field in ("discount", "charges") and a is None and b is None:
            continue
        if a is None or b is None:
            diff(field, a, b, "missing")
        elif not same_currency:
            diff(field, a, b, "currency_unconfirmed")
        elif abs(a - b) > eps:
            diff(field, a, b, "different")

    def group(items):
        out = defaultdict(list)
        for item in items:
            out[normalized(item.description)].append(item)
        return out
    a_items, b_items = group(left.line_items), group(right.line_items)
    if not a_items or not b_items:
        diff("line_items", len(left.line_items), len(right.line_items), "missing")
    else:
        for name in sorted(set(a_items) | set(b_items), key=lambda x: x or ""):
            a, b = a_items.get(name, []), b_items.get(name, [])
            field = f"line_items[{name or 'unnamed'}]"
            if not name or len(a) > 1 or len(b) > 1:
                diff(field, len(a), len(b), "ambiguous")
                continue
            if not a or not b:
                diff(field, len(a), len(b), "missing")
                continue
            for attr in ("quantity", "unit_price", "amount"):
                x, y = getattr(a[0], attr), getattr(b[0], attr)
                if x is None or y is None:
                    diff(f"{field}.{attr}", x, y, "missing")
                elif attr != "quantity" and not same_currency:
                    diff(f"{field}.{attr}", x, y, "currency_unconfirmed")
                elif abs(x - y) > (Decimal(0) if attr == "quantity" else eps):
                    diff(f"{field}.{attr}", x, y, "different")
    return {"status": "matched" if not differences else "needs_review", "differences": differences}


def compare_documents(left_records, right_records) -> dict:
    def grouped(records):
        groups = defaultdict(list)
        for record in records:
            invoice = Invoice.model_validate(record.data)
            groups[identity(invoice)].append((record.id, invoice))
        return groups
    left, right = grouped(left_records), grouped(right_records)
    matches = []
    for key in sorted(set(left) | set(right), key=lambda k: k or ("", "")):
        a, b = left.get(key, []), right.get(key, [])
        identity_data = {"supplier": key[0], "invoice_number": key[1]} if key else None
        if key is None or len(a) > 1 or len(b) > 1:
            matches.append({"identity": identity_data, "status": "ambiguous",
                            "left_ids": [x[0] for x in a], "right_ids": [x[0] for x in b]})
        elif not a or not b:
            matches.append({"identity": identity_data, "status": "unmatched",
                            "left_ids": [x[0] for x in a], "right_ids": [x[0] for x in b]})
        else:
            matches.append({"identity": identity_data, "left_id": a[0][0], "right_id": b[0][0],
                            **compare_invoice(a[0][1], b[0][1])})
    return {"match": bool(matches) and all(m["status"] == "matched" for m in matches), "invoices": matches}
