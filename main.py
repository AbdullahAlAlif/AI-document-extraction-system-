import logging
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile

from extraction import HANDLERS, extract_text
from llm_parsing import parse_resume_hybrid
from parsing import missing_fields
from schemas import ExtractionResult

log = logging.getLogger("api")
app = FastAPI(title="Resume Extraction API")


@app.post("/extract", response_model=ExtractionResult)
def extract(file: UploadFile) -> ExtractionResult:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in HANDLERS:
        raise HTTPException(415, f"unsupported file type: {suffix or 'unknown'}")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"  # fixed name, so the client's filename is never used
        path.write_bytes(file.file.read())
        try:
            text, tools = extract_text(path)
        except Exception as e:  # corrupted, encrypted, unreadable
            log.exception("extraction failed")
            raise HTTPException(422, f"could not read file: {e}") from e

    if not text.strip():
        raise HTTPException(422, "no text could be extracted from the file")

    data, method = parse_resume_hybrid(text)
    return ExtractionResult(
        data=data, missing_fields=missing_fields(data), tools_used=tools, parsing=method
    )