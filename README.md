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
