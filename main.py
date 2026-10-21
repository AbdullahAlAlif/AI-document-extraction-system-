import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile

from pipeline import (
    ExtractionError,
    UnsupportedFile,
    build_summary,
    process_file,
    process_named,
    save_json,
)
from schemas import ExtractionResult

app = FastAPI(title="Resume Extraction API")


def store_upload(file: UploadFile, folder: str) -> tuple[Path, str]:
    name = Path(file.filename or "upload").name
    path = Path(folder) / f"upload{Path(name).suffix.lower()}"  # fixed name: the client's filename is never a path
    path.write_bytes(file.file.read())
    return path, name


@app.post("/extract", response_model=ExtractionResult)
def extract(file: UploadFile) -> ExtractionResult:
    with tempfile.TemporaryDirectory() as tmp:
        path, name = store_upload(file, tmp)
        try:
            result = process_file(path)
        except UnsupportedFile as e:
            raise HTTPException(415, str(e)) from e
        except ExtractionError as e:
            raise HTTPException(422, str(e)) from e
    save_json(name, result)
    return result


@app.post("/extract/batch")
def extract_batch(files: list[UploadFile]) -> dict:
    start, entries = time.perf_counter(), []
    with tempfile.TemporaryDirectory() as tmp:
        for file in files:  # one after another: the OCR code shares state
            path, name = store_upload(file, tmp)
            entries.append(process_named(path, name))
    return build_summary(entries, time.perf_counter() - start)