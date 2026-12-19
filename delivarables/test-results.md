# Test results

Run against the source at commit 0d7e372, with the current invoice layout changes.
The following results were measured on Windows on 2026-12-19.

| Check | Result |
| --- | --- |
| Python pytest | 29 passed, 1 skipped, 1 warning |
| React Vitest | 4 passed |
| Vite production build | Passed |
| Live PostgreSQL/Redis test | Skipped, requires running stack |

The Python run enabled real embedding tests and used the installed Tesseract
executable. The warning concerned the deprecated pandas xlrd engine for XLS.
The suite uses SQLite for database tests. A passing suite does not verify the
Compose deployment or browser end-to-end tests.

## Reproduce

From the repository root with Python 3.12 and the development dependencies
installed, and Tesseract installed for OCR tests

~~~powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
$env:RUN_EMBEDDING_TESTS = '1'
.\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:RUN_EMBEDDING_TESTS
~~~

The first embedding run may need network access to download the local model.

~~~powershell
Set-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
Set-Location ..
~~~

Browser tests use mocked API responses. They were not verified in this environment
because the browser process could not launch under the host restrictions.

For the live stack, start Docker Compose and run

~~~powershell
docker compose up -d --build
$env:INTEGRATION_API_URL = 'http://127.0.0.1:18000'
.\.venv\Scripts\python.exe -m pytest -q tests/test_live_stack.py
Remove-Item Env:INTEGRATION_API_URL
~~~

The live test creates synthetic records. Docker was unavailable for this run.

## Evaluation

See ../evaluation/report.md and ../evaluation/report.json for per-document
measurements. The latest run processed 13 synthetic inputs in 3.828 seconds.
It extracted 108/108 fields from 12 valid documents. One deliberately corrupt
PDF failed as expected. Gemini was disabled. These small template-based results
do not establish real-world accuracy or production throughput.
