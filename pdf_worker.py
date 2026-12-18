"""Keep PyMuPDF in a separate process from FastAPI's request threads."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from threading import Lock

from pipeline import process_file
from schemas import ExtractionResult

_pool: ProcessPoolExecutor | None = None
_lock = Lock()


def process_upload(path: Path, name: str) -> ExtractionResult:
    global _pool
    if path.suffix.lower() != ".pdf":
        return process_file(path, name)
    with _lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"))
        pool = _pool
    return pool.submit(process_file, path, name).result()


def shutdown() -> None:
    global _pool
    with _lock:
        if _pool is not None:
            _pool.shutdown(wait=True)
            _pool = None
