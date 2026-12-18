from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


class Invoice(BaseModel):
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    discount: Decimal | None = None
    charges: Decimal | None = None
    currency: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)


class SourcePart(BaseModel):
    text: str
    page: int | None = None
    sheet: str | None = None
    row: int | None = None


class ExtractedInvoice(BaseModel):
    data: Invoice
    source_pages: list[int] = Field(default_factory=list)
    source_sheet: str | None = None
    source_rows: list[int] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    parsing: Literal["rules", "rules+llm", "spreadsheet"] = "rules"


class ExtractionResult(BaseModel):
    filename: str
    invoices: list[ExtractedInvoice]
    tools_used: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
