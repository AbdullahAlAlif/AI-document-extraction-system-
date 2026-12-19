# Extraction evaluation

Synthetic, generated fixtures. Local rules and OCR only. Gemini is disabled.
A successful document returns at least one invoice. Corrupt inputs are included in the overall failure rate.
Field accuracy uses nine fields per valid document, with failed documents counting as zero correct. Line items are compared as a complete normalized list. Monetary values use Decimal equality.

- Python 3.12.13 on Windows AMD64
- PyMuPDF 1.28.2, Tesseract executable availability depends on the host
- Field accuracy 108/108 (100.0%)
- Valid document success 12/12 (100.0%)
- Overall document success 12/13 (92.3%)
- Overall failure rate 1/13 (7.7%)
- Total processing time 3.828 s; mean 0.294 s per document

| File | Type | Result | Correct fields | Seconds |
| --- | --- | --- | --- | ---: |
| case-001.pdf | pdf | Success | 9/9 | 0.0212 |
| case-002.pdf | pdf | Success | 9/9 | 0.0064 |
| case-003.pdf | pdf | Success | 9/9 | 0.0043 |
| case-004.pdf | scan_pdf | Success | 9/9 | 1.6241 |
| case-005.pdf | scan_pdf | Success | 9/9 | 0.5860 |
| case-006.png | png | Success | 9/9 | 0.5538 |
| case-007.jpg | jpg | Success | 9/9 | 0.5111 |
| case-008.tiff | tiff | Success | 9/9 | 0.4834 |
| case-009.xlsx | xlsx | Success | 9/9 | 0.0160 |
| case-010.xls | xls | Success | 9/9 | 0.0193 |
| case-011.csv | csv | Success | 9/9 | 0.0007 |
| case-012.csv | csv | Success | 9/9 | 0.0006 |
| case-013.pdf | corrupt | Failed (expected failure) | — | 0.0007 |

## Errors

- case-013.pdf · ExtractionError: Could not read document: Failed to open stream

These results describe this small synthetic dataset and the host used for this run. They do not establish accuracy on real invoices or production throughput.
