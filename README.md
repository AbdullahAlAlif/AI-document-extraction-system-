# Invoice Document Extraction

Commit 1 provides local, synchronous invoice extraction for PDF, JPG, PNG, TIFF, XLSX, XLS and CSV. The FastAPI server accepts one file or a batch. A Streamlit client is available for a quick demo. Background jobs, database storage, financial validation, search and the React dashboard are planned for later commits.

## Windows setup

Install Python 3.12 and the Tesseract OCR executable with English language data. Tesseract is a separate system dependency. If it is not on PATH, set TESSERACT_CMD to the full path of tesseract.exe in each terminal that runs extraction.

In PowerShell, open the project folder and run

~~~powershell
Set-Location -LiteralPath 'D:\Projects\ML\Ai excraticon\AI-document-extraction-system-'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
~~~

If necessary, set the OCR executable to your installation location

~~~powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:TESSERACT_CMD --version
~~~

## Run the API

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
~~~

Open http://127.0.0.1:8000/docs and use POST /extract or POST /extract/batch. GET /health checks the server. Uploads are processed synchronously and temporary files are removed after the request. The default limit is 100 MB per file, configurable with MAX_UPLOAD_MB before starting the server.

## Test

Run automated tests from the project folder

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
~~~

Tests generate temporary PDFs, images, TIFFs, XLSX, XLS and CSV files. OCR routing and Gemini responses are mocked. The real OCR test runs when Tesseract is on PATH or TESSERACT_CMD is set, and otherwise is skipped. A live Gemini request is never made by the test suite.

Generate demo files and try an upload

~~~powershell
.\.venv\Scripts\python.exe examples\generate_demo.py
curl.exe -F "file=@examples\generated\invoice.pdf" http://127.0.0.1:8000/extract
curl.exe -F "files=@examples\generated\invoice.pdf" -F "files=@examples\generated\invoices.xlsx" http://127.0.0.1:8000/extract/batch
~~~

Open the generated scan.png or scan.tiff in Swagger to test actual OCR. The demo generator also creates invoices.csv and a deliberately corrupt broken.pdf. The corrupt file should return HTTP 422. Use the API docs to inspect results and missing_fields.

For local batch processing

~~~powershell
.\.venv\Scripts\python.exe batch.py examples\generated
~~~

The batch command writes output/invoice_batch.json and exits with a nonzero status if any input failed. The deliberately corrupt demo file will cause that status.

## Optional Streamlit client

Keep the API running. In another PowerShell terminal in the project folder, run

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

## Optional Gemini enrichment

Local rules run by default. To opt in, set these variables before starting the API. Use a model available to your Google project. Enabling this sends extracted invoice text to Google and may incur charges. Obtain approval for the data before enabling it.

~~~powershell
$env:ENABLE_GEMINI = '1'
$env:GEMINI_API_KEY = '<your key>'
$env:GEMINI_MODEL = 'gemini-3.8-flash'
~~~

The parser fills missing fields only when the value appears in the supplied text. This is a basic evidence check and does not guarantee the value belongs to the right field. If the API fails, local results are retained with a warning. Disable it with Remove-Item Env:ENABLE_GEMINI. Never commit API keys.

## Commit 1 checklist

- [x] Invoice schemas replace resume schemas, including line items and decimal amounts.
- [x] PDF and image extraction retained and extended to TIFF.
- [x] XLSX, XLS and CSV parsing with multiple sheets.
- [x] Page-by-page PDF processing and source page tracking.
- [x] OCR retry with contrast enhancement and upscaling for weak recognition.
- [x] Corrupt and password-protected files return extraction errors.
- [x] Invoice rules and optional Gemini enrichment.
- [x] Missing values remain null or empty, with missing_fields reported.
- [x] Automated extraction and API tests, including mocked OCR and AI.
- [ ] Live Gemini verification requires your API key and approval to send data.
- [ ] Real OCR verification requires Tesseract on your machine.

## Limitations

PDF text is processed one page at a time, and adjacent pages sharing an invoice number are combined. Continuation pages without an invoice number remain separate. Multiple invoices on one PDF page and arbitrary table layouts are not reliably separated. Rules expect explicit field labels. Spreadsheet headers must include an invoice number and at least one other recognized column. Repeated rows with the same supplier and invoice number on a sheet are grouped as line items.

The API isolates PDF work in one spawned process because PyMuPDF does not support multithreaded use. Other file types can be handled by request threads. The PDF bytes and final results are held in memory. Large scanned PDFs can take a long time. The next commit will introduce durable background jobs and bounded workers. This prototype has no authentication and should be kept on a trusted local network.
