# Document Intelligence System

Invoice extraction for PDF, JPG, PNG, TIFF, XLSX, XLS and CSV, with background processing, PostgreSQL storage and financial validation.

## Run with Docker Compose

Install Docker with Compose, then run from the project folder in PowerShell

~~~powershell
Set-Location -LiteralPath 'D:\Projects\ML\Ai excraticon\AI-document-extraction-system-'
docker compose up --build
~~~

Open http://127.0.0.1:8000/docs. The migration service creates the database tables before the API and worker start. Two Celery worker processes are configured in compose.yaml. The container includes Tesseract with English language data.

Stop the services with

~~~powershell
docker compose down
~~~

Database and uploaded files remain in named volumes. Removing volumes deletes stored data. The included database credentials are for local development only.

## Try an upload

Generate synthetic sample files using a local Python environment with requirements-dev.txt installed

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe examples\generate_demo.py
~~~

In Swagger, use POST /documents/upload with one or more files from examples/generated. The response returns document IDs. Then call GET /documents/{id}/status and GET /documents/{id} to inspect status, extracted text, invoices, validation errors and history.

Alternatively, in PowerShell

~~~powershell
$upload = curl.exe -F "files=@examples/generated/invoice.pdf" http://127.0.0.1:8000/documents/upload | ConvertFrom-Json
$id = $upload.documents[0].id
Invoke-RestMethod "http://127.0.0.1:8000/documents/$id/status"
Invoke-RestMethod "http://127.0.0.1:8000/documents/$id"
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/documents/$id/reprocess"
~~~

Statuses are queued, processing, completed, needs_review and failed. Reprocessing creates a new run token and prevents old runs from replacing newer results. The old result remains visible until the new run completes.

## Run locally without containers

Use Python 3.12, PostgreSQL and Redis. Install Tesseract separately for OCR. Configure the connection URLs and shared upload directory in .env or in each terminal. Copy .env.example as a starting point.

~~~powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m alembic upgrade head
~~~

Start the API in one terminal

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
~~~

Start a worker in another terminal

~~~powershell
.\.venv\Scripts\python.exe -m celery -A tasks:celery_app worker --loglevel=INFO --pool=solo
~~~

The solo pool is for Windows development. Use Linux containers with prefork workers for parallel processing. On Linux, set --concurrency=2 to start with two worker processes. Each worker handles one document at a time.

If Tesseract is not on PATH, set TESSERACT_CMD to its full executable path in the worker terminal. Gemini is off by default. To enable it, set ENABLE_GEMINI=1, GEMINI_API_KEY and optionally GEMINI_MODEL in the worker environment. This sends invoice text to Google and may incur charges.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic check
~~~

The automated suite uses isolated SQLite databases and an eager Celery task. The migration check requires a configured database with migrations applied. OCR is mocked in routing tests; the real OCR test is skipped if Tesseract is unavailable. The suite does not exercise a live Redis broker or PostgreSQL advisory locks. Use the Compose upload flow to verify those services together.

To run the opt-in end-to-end test against the running Compose stack, use

~~~powershell
$env:INTEGRATION_API_URL = 'http://127.0.0.1:8000'
.\.venv\Scripts\python.exe -m pytest -q tests/test_live_stack.py
Remove-Item Env:INTEGRATION_API_URL
~~~

This test creates synthetic documents in the running database and checks duplicate detection and reprocessing.
## Optional Streamlit client

With the API and worker running, open another terminal

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Refresh statuses to view results and validation warnings. The older synchronous /extract and /extract/batch endpoints remain available for local extraction without persistence.

## Validation and storage

Financial checks use Decimal values. Missing fields, negative values, incomplete line items, line totals, subtotal and total mismatches are flagged. The total calculation includes optional discounts and charges. The comparison tolerance is one minor currency unit, with special handling for common zero- and three-decimal currencies. Credit notes with negative values require review.

Duplicate detection compares normalized supplier and invoice number. PostgreSQL transaction locks serialize checks for matching identities across workers. SQLite is used for tests and does not provide the same concurrency guarantees.

PostgreSQL stores document metadata, text, structured invoices, validation errors and processing events. Original files live in the shared upload directory under generated names. Unexpected worker errors are retried twice. Invalid documents fail immediately and can be reprocessed through the API.

## Commit 2 checklist

- [x] PostgreSQL models and Alembic migration
- [x] Redis and Celery configuration with bounded worker concurrency
- [x] Background upload, status and result endpoints
- [x] Failed-job reprocessing and processing history
- [x] Structured results and extracted text persistence
- [x] Duplicate invoice and financial validation rules
- [x] Tests for validation, persistence, job failures and API flow
- [x] Docker Compose configuration
- [ ] Live PostgreSQL and Redis integration verification with Docker

## Limitations

This is a local prototype. Add authentication, access controls, upload limits at the reverse proxy and a retention policy before handling real financial data. Queue publication and database commits are separate operations. A publication failure is recorded for manual reprocessing. Large PDFs and extracted text are still held in memory. Search, manual corrections, reconciliation and the React interface are planned for later commits.
