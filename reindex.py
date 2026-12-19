"""Queue indexing for existing completed documents after migration."""
from sqlalchemy import select

from database import SessionLocal
from models import Document
from search_index import queue_index, refresh_chunks


def main():
    last, count = "", 0
    while True:
        with SessionLocal.begin() as db:
            docs = db.scalars(select(Document).where(
                Document.id > last, Document.status.in_(["completed", "needs_review"]))
                .order_by(Document.id).limit(100).with_for_update()).all()
            if not docs:
                break
            jobs = []
            for doc in docs:
                doc.search_revision += 1
                doc.index_status, doc.index_error = "queued", None
                refresh_chunks(db, doc)
                jobs.append((doc.id, doc.search_revision))
            last = docs[-1].id
        for doc_id, revision in jobs:
            queue_index(doc_id, revision)
        count += len(jobs)
    print(f"Submitted indexing for {count} documents; check index_status for failures")


if __name__ == "__main__":
    main()
