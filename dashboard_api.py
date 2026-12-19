"""Aggregated counts for the review dashboard."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from documents_api import get_db
from models import Document

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def summary(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    return {"total": sum(counts.values()), "statuses": counts}
