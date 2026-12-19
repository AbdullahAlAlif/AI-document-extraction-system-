from decimal import Decimal

from invoice_parser import missing_fields, parse_invoice
from validation import validate_invoice


LAYOUT = """Harborline Medical Supply                             INVOICE
           Medical equipment & clinical supplies
248 Harbor Avenue, Suite 210
Port Mason, MA 02110
billing@harborline.example  | +1 (617) 555-0148
BILL TO                                                     INVOICE DETAILS
Westbridge Community Clinic                                   Invoice no.                 HMS-2026-0841
76 Orchard Street                                                         Invoice date                 Dec 12, 2026
Port Mason, MA 02111                                      Due date                     Jan 11, 2027
                                                                  Purchase order                   PO-48726
  DESCRIPTION                                      QTY        UNIT PRICE         AMOUNT
   Digital blood pressure monitor                              12           $145.00           $1,740.00
  Pulse oximeter, fingertip                                    4             $89.50             $358.00
  Mobile equipment stand                                    2             $210.00           $420.00
                                                                      Subtotal                       $2,518.00
                                                                 Sales tax (8%)                  $201.44
                                               TOTAL DUE            $2,719.44
Payment terms
Net 30. Please include the invoice number with your payment.
"""


def test_column_layout():
    invoice = parse_invoice(LAYOUT)
    assert invoice.invoice_number == "HMS-2026-0841"
    assert invoice.invoice_date.isoformat() == "2026-12-12"
    assert invoice.supplier_name == "Harborline Medical Supply"
    assert invoice.customer_name == "Westbridge Community Clinic"
    assert invoice.currency == "USD"
    assert invoice.tax == Decimal("201.44")
    assert invoice.total == Decimal("2719.44")
    assert len(invoice.line_items) == 3
    assert invoice.line_items[0].amount == Decimal("1740.00")
    assert not missing_fields(invoice)
    assert not validate_invoice(invoice)


def test_ambiguous_dollar_is_not_currency():
    assert parse_invoice("Total: $20.00").currency is None
