"""Synchronous first-commit pipeline. Background jobs and persistence come next."""
from pathlib import Path

from extraction import DOCUMENT_EXT, iter_text
from invoice_parser import missing_fields, parse_invoice
from llm_parsing import enrich_invoice
from schemas import ExtractedInvoice, ExtractionResult
from spreadsheet import extract_sheets


class UnsupportedFile(ValueError):
    pass


class ExtractionError(ValueError):
    pass


def process_file(path: Path, filename: str | None = None, text_sink=None) -> ExtractionResult:
    suffix = path.suffix.lower()
    if suffix not in DOCUMENT_EXT:
        raise UnsupportedFile(f"Unsupported file type: {suffix or 'unknown'}")
    tools, warnings, results = set(), [], []
    try:
        if suffix in {".csv", ".xlsx", ".xls"}:
            tools.add("csv" if suffix == ".csv" else "pandas")
            results, warnings = extract_sheets(path, text_sink)
        else:
            # Keep pages separate so a 1,000-page file is never one LLM prompt.
            # Merge adjacent pages only when they explicitly share an invoice number.
            for part in iter_text(path, tools):
                if text_sink:
                    text_sink(f"--- Page {part.page} ---\n{part.text}")
                if not part.text.strip():
                    warnings.append(f"Page {part.page}: no text extracted")
                    continue
                data = parse_invoice(part.text)
                data, used_llm, notes = enrich_invoice(part.text, data)
                if used_llm:
                    tools.add("gemini")
                if (results and data.invoice_number and
                        results[-1].data.invoice_number == data.invoice_number and
                        (not data.supplier_name or not results[-1].data.supplier_name or
                         data.supplier_name.casefold() == results[-1].data.supplier_name.casefold())):
                    prev = results[-1]
                    prev.source_pages.append(part.page)
                    prev.warnings.extend(notes)
                    for field, value in data.model_dump(exclude_none=True).items():
                        if field == "line_items":
                            from schemas import LineItem
                            prev.data.line_items.extend(LineItem.model_validate(v) for v in value)
                        elif getattr(prev.data, field) is None:
                            setattr(prev.data, field, getattr(data, field))
                    if used_llm:
                        prev.parsing = "rules+llm"
                else:
                    results.append(ExtractedInvoice(data=data, source_pages=[part.page],
                                                    warnings=notes, parsing="rules+llm" if used_llm else "rules"))
        if not results:
            raise ExtractionError("No readable invoice records found")
        for result in results:
            result.missing_fields = missing_fields(result.data)
        return ExtractionResult(filename=filename or path.name, invoices=results,
                                tools_used=sorted(tools), warnings=warnings)
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"Could not read document: {exc}") from exc
