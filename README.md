# Document Intelligence

A document extraction workspace for processing invoices and reviewing extracted data.
The application supports PDFs, images, and spreadsheets, with validation and search.
A background worker processes uploads and stores results in PostgreSQL.

## Dashboard
![Document workspace dashboard](assets/document-workspace.png)

## Quick start
1. Install Docker Desktop and open it.
2. Run `docker compose up -d --build` from the project directory.
3. Open http://localhost:3000 for the dashboard or http://localhost:18000/docs for the API.
4. Run `docker compose down` to stop the services.

## Submission documentation

- [Architecture and database schema](delivarables/architecture.md)
- [Test results and reproduction commands](delivarables/test-results.md)
- [Measured extraction evaluation](evaluation/report.md)
- [AI prompts and development disclosure](delivarables/ai-disclosure.md)

## Development setup

For local Python checks, install Python 3.12 and Tesseract for OCR.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
~~~

For frontend development with the API running, install Node.js 22.12 or newer.

~~~powershell
Set-Location frontend
npm.cmd ci
$env:API_PROXY_TARGET = 'http://localhost:18000'
npm.cmd run dev
~~~

Open http://localhost:5173. See the test results guide for additional checks.

The repository currently includes tracked files under documents/ and output/.
Review them for sensitive information and permission to distribute before
sharing the repository. Ignoring a path does not remove previously tracked files.
