# Document Intelligence System

Invoice extraction for PDF, JPG, PNG, TIFF, XLSX, XLS and CSV, with background processing, financial validation, search, document verification and a React dashboard.

## Run with Docker Compose

Install Docker with Compose, then run from the project folder in PowerShell

~~~powershell
Set-Location -LiteralPath 'D:\Projects\ML\Ai excraticon\AI-document-extraction-system-'
docker compose up --build
~~~

Open http://127.0.0.1:3000 for the React dashboard or http://127.0.0.1:8000/docs for the API documentation. The migration service creates the database tables before the API and worker start. Two Celery worker processes are configured in compose.yaml. The container includes Tesseract with English language data.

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

## Search and review

After upgrading an existing installation, run migrations and queue embeddings for previously processed documents. New uploads and corrections index automatically.

~~~powershell
docker compose up --build -d
docker compose exec api python reindex.py
~~~

The local FastEmbed model downloads on first use and is cached in the models volume. The API and workers need network access for the initial download. Keyword search remains available while semantic indexing is queued or failed. Inspect index_status and index_error in the document response. Retry one document with POST /documents/{id}/reindex.

| Endpoint | Purpose |
| --- | --- |
| GET /documents | List documents with status, supplier, currency and date filters |
| GET /search?q=laptop | Keyword search with optional filters and pagination |
| POST /search/semantic | Search by meaning using local embeddings |
| PATCH /documents/{id}/invoices/{invoice_id} | Correct fields and revalidate |
| POST /verify | Compare a PDF with another PDF or spreadsheet |
| GET /verify/{id} | Retrieve a saved verification |

Example semantic request body

~~~json
{
  "query": "computer equipment purchases",
  "currency": "USD",
  "date_from": "2025-01-01",
  "limit": 10
}
~~~

Read the document revision and invoice ID before submitting a correction

~~~json
{
  "expected_revision": 1,
  "reviewer": "Reviewer",
  "changes": {"total": "110.00"}
}
~~~

Corrections are audited and revalidated. A stale revision returns HTTP 409. Reprocessing replaces extracted results and corrections when the new run succeeds. Reviewer names are supplied by the caller and are not authenticated.

Example verification request

~~~json
{
  "left_document_id": "PDF_DOCUMENT_ID",
  "right_document_id": "PDF_OR_SPREADSHEET_DOCUMENT_ID"
}
~~~

Verification matches supplier and invoice number, then compares fields and line items. Missing or ambiguous matches require review. The saved result includes document revisions and validation statuses. A match means the extracted values agree, even if both documents contain the same calculation error.

Keyword search uses PostgreSQL full-text search on bounded chunks. A query's terms must match within a chunk. Semantic search uses pgvector cosine distance over locally generated 384-dimensional embeddings. Search includes original OCR text and current corrected fields, so an old OCR value may still match a keyword. The first model is English-oriented.

## Commit 3 checklist

- [x] Document listing, filtering and keyword search
- [x] Local semantic embeddings and pgvector storage
- [x] Background indexing, backfill and reindexing
- [x] Audited manual corrections and revalidation
- [x] PDF-to-PDF and PDF-to-spreadsheet comparison
- [x] Saved verification results
- [x] Automated search, correction, comparison and embedding tests
- [ ] Live PostgreSQL and Redis integration verification

Run the optional real embedding tests after installing requirements-dev.txt

~~~powershell
$env:RUN_EMBEDDING_TESTS = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_real_embeddings.py
Remove-Item Env:RUN_EMBEDDING_TESTS
~~~

PostgreSQL needs permission to create the vector extension during migration. The Compose database image includes it.

## Limitations

This is a local prototype. Add authentication, access controls, upload limits at the reverse proxy and a retention policy before handling real financial data. Queue publication and database commits are separate operations. A publication failure is recorded for manual reprocessing. Large PDFs and extracted text are still held in memory. The dashboard and evaluation are intended for a local prototype. The bundled evaluation uses synthetic invoices and does not measure real-world accuracy or production throughput.

## React dashboard

Start the stack with `docker compose up --build` and open http://127.0.0.1:3000. Use **Upload documents** to select multiple files or add the bundled sample files. The workspace refreshes processing statuses automatically. Open a document to view its original, extracted values, validation issues and history, or submit a correction. Search supports keyword and semantic modes. Verification compares two processed documents.

For frontend development, install Node.js 22.12 or newer. With the API and worker running, use another terminal

~~~powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
~~~

Open http://127.0.0.1:5173. The development server proxies /api to http://127.0.0.1:8000. Set API_PROXY_TARGET to override that address.

Frontend checks

~~~powershell
npm.cmd test
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
~~~

The browser tests use mocked API responses. To use an installed Microsoft Edge instead, set `$env:PLAYWRIGHT_CHANNEL = 'msedge'` before running the browser tests. Remove the variable afterward.

## Labeled evaluation

The evaluation generates labeled synthetic PDFs, scans, images and spreadsheets, plus one corrupt PDF. It runs the local extraction pipeline with Gemini disabled. Install the development requirements and Tesseract, then run from the project root

~~~powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
.\.venv\Scripts\python.exe evaluation\evaluate.py
~~~

The script writes [report.md](evaluation/report.md) and [report.json](evaluation/report.json). The recorded Windows run extracted 108/108 fields across 12 valid documents. Valid-document success was 12/12, overall success was 12/13 and the expected corrupt-file failure rate was 1/13. Processing took 5.620 seconds total, averaging 0.432 seconds per input. Field accuracy compares nine fields per valid document, including the full line-item list. Failed valid documents count as incorrect. The small, template-based dataset cannot establish accuracy on real invoices.

## Commit 4 checklist

- [x] React workspace, upload, status polling and document review
- [x] Manual corrections, search and document verification in the dashboard
- [x] Dashboard summary and original-file API endpoints
- [x] Docker Compose frontend service
- [x] Frontend unit tests and browser test suite
- [x] Labeled synthetic dataset, evaluation script and measured report
- [ ] Live Compose integration verification requires Docker, PostgreSQL and Redis