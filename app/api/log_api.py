from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.log import ClassificationLogRead
from app.services.log_service import LogService

router = APIRouter(prefix="/logs", tags=["logs"])
log_service = LogService()


@router.get("/email/{email_id}", response_model=list[ClassificationLogRead])
def list_email_logs(email_id: int, db: Session = Depends(get_db)) -> list[ClassificationLogRead]:
    """Return all classification logs for one email."""
    return log_service.list_email_logs(db=db, email_id=email_id)
