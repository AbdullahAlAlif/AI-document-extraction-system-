# Architecture and database

## System flow

~~~mermaid
flowchart LR
  U[Reviewer] --> F[React dashboard]
  F --> A[FastAPI]
  A --> DB[(PostgreSQL and pgvector)]
  A --> V[Shared upload volume]
  A --> R[(Redis broker)]
  R --> W[Celery workers]
  W --> V
  W --> P[PDF text / Tesseract OCR / spreadsheet parsing]
  P --> I[Invoice rules and optional Gemini enrichment]
  I --> C[Financial validation and duplicate checks]
  C --> DB
  W --> E[Local FastEmbed indexing]
  E --> DB
  A --> S[Keyword and semantic search]
  S --> DB
~~~

The API saves uploaded files under generated names and publishes jobs to Redis.
Workers extract text or spreadsheet rows, produce invoice records, validate them,
and save processing events. Indexing creates searchable chunks and embeddings.
The dashboard polls status and supports corrections, reprocessing, search and
document comparisons. Compose runs two worker processes by default.

Digital PDF text is read directly. Scanned pages and images use Tesseract.
XLSX, XLS and CSV use the spreadsheet parser. Gemini enrichment is optional and
disabled in Compose. When enabled, missing fields may be sent to the configured
Google API. Review the data policy and cost before enabling it.

## Logical schema

~~~mermaid
erDiagram
  DOCUMENTS ||--o{ INVOICES : contains
  INVOICES ||--o{ VALIDATION_ERRORS : has
  DOCUMENTS ||--o{ PROCESSING_HISTORY : records
  DOCUMENTS ||--o{ DOCUMENT_CHUNKS : indexes
  DOCUMENTS ||--o{ VERIFICATION_RUNS : left_document
  DOCUMENTS ||--o{ VERIFICATION_RUNS : right_document
  DOCUMENTS {
    string id PK
    string storage_name
    string filename
    string status
    string run_token
    text extracted_text
    text search_text
    int search_revision
    string index_status
    json metadata_json
  }
  INVOICES {
    string id PK
    string document_id FK
    json data
    json source
    text supplier_key
    text number_key
  }
  VALIDATION_ERRORS {
    string id PK
    string invoice_id FK
    string rule
    string field
    text message
  }
  PROCESSING_HISTORY {
    int id PK
    string document_id FK
    string event
    json details
    datetime created_at
  }
  DOCUMENT_CHUNKS {
    string id PK
    string document_id FK
    int revision
    string model
    text text
    vector embedding
  }
  VERIFICATION_RUNS {
    string id PK
    string left_document_id FK
    string right_document_id FK
    json result
    datetime created_at
  }
~~~

The schema is defined in models.py and migrations/versions. Original files are
stored on the shared volume. PostgreSQL stores metadata and extracted content.
The vector column has 384 dimensions. Search uses a GIN text index and an HNSW
vector index. The local test suite uses SQLite for many tests, so PostgreSQL
locking and index behavior require the live integration test.

## Operational limits

The prototype has no authentication or authorization. Do not expose it publicly
or upload sensitive documents without appropriate controls. Broker publication
and database commits are separate operations. Failed jobs can be reprocessed.
Large documents can consume substantial memory. Verify throughput on representative
files before production use.
