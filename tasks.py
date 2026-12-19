"""Celery entry point. Each prefork worker handles one document at a time."""
from celery import Celery

from config import REDIS_URL
from jobs import mark_failed, run_document

celery_app = Celery("document_intelligence", broker=REDIS_URL)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=5,
)


@celery_app.task(bind=True, max_retries=2, name="documents.process")
def process_document(self, doc_id: str, token: str):
    redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    try:
        return run_document(doc_id, token, resume=bool(self.request.retries or redelivered))
    except Exception as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))
        mark_failed(doc_id, token, f"Worker error: {type(exc).__name__}")
        raise


@celery_app.task(bind=True, max_retries=2, name="documents.index")
def index_document(self, doc_id: str, revision: int):
    from search_index import fail_index, index_document_data
    try:
        return index_document_data(doc_id, revision)
    except Exception as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))
        fail_index(doc_id, revision, f"Indexing failed: {type(exc).__name__}")
        raise
