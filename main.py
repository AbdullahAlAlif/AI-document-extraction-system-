"""Document intelligence API and legacy synchronous extraction endpoints."""
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile

from documents_api import router as documents_router
from dashboard_api import router as dashboard_router
from search_api import router as search_router
from corrections import router as corrections_router
from verification_api import router as verification_router
from extraction import DOCUMENT_EXT
from pipeline import ExtractionError, UnsupportedFile
from schemas import ExtractionResult
from pdf_worker import process_upload, shutdown

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    shutdown()

app = FastAPI(title="Document Intelligence API", version="1.0.0", lifespan=lifespan)
app.include_router(documents_router)
app.include_router(dashboard_router)
app.include_router(search_router)
app.include_router(corrections_router)
app.include_router(verification_router)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "100")) * 1024 * 1024


def store_upload(file: UploadFile, folder: str) -> tuple[Path, str]:
    name = (file.filename or "upload").replace("\\", "/").split("/")[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in DOCUMENT_EXT:
        raise HTTPException(415, f"Unsupported file type: {suffix}")
    # Each upload gets a separate temporary directory, including within a batch.
    folder_path = Path(tempfile.mkdtemp(dir=folder))
    path = folder_path / ("upload" + suffix)
    size = 0
    with path.open("wb") as output:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Upload exceeds configured size limit")
            output.write(chunk)
    return path, name


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/extract", response_model=ExtractionResult)
def extract(file: UploadFile) -> ExtractionResult:
    with tempfile.TemporaryDirectory() as tmp:
        path, name = store_upload(file, tmp)
        try:
            return process_upload(path, name)
        except UnsupportedFile as exc:
            raise HTTPException(415, str(exc)) from exc
        except ExtractionError as exc:
            raise HTTPException(422, str(exc)) from exc


@app.post("/extract/batch")
def extract_batch(files: list[UploadFile]) -> dict:
    entries = []
    with tempfile.TemporaryDirectory() as tmp:
        for file in files:
            try:
                path, name = store_upload(file, tmp)
                result = process_upload(path, name)
                entries.append({"file": name, "status": "success", "result": result.model_dump(mode="json")})
            except (HTTPException, ExtractionError) as exc:
                entries.append({"file": file.filename, "status": "failed",
                                "error": str(exc.detail if isinstance(exc, HTTPException) else exc)})
    return {"total": len(entries), "succeeded": sum(e["status"] == "success" for e in entries),
            "failed": sum(e["status"] == "failed" for e in entries), "files": entries}
