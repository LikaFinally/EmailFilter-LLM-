from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import DatabaseWriteUnavailableError, ensure_sqlite_writable, get_db
from app.schemas.classification import ClassificationCorrectionCreate, ClassificationRead
from app.services.classification_service import (
    CategoryNotFoundError,
    ClassificationNotFoundError,
    ClassificationService,
)

router = APIRouter(prefix="/classifications", tags=["classifications"])
classification_service = ClassificationService()


@router.get("", response_model=list[ClassificationRead])
def list_classifications(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ClassificationRead]:
    """Return stored classification results."""
    return classification_service.list_classifications(db=db, skip=skip, limit=limit)


@router.get("/{classification_id}", response_model=ClassificationRead)
def get_classification(
    classification_id: int,
    db: Session = Depends(get_db),
) -> ClassificationRead:
    """Return one classification result."""
    try:
        return classification_service.get_classification(db=db, classification_id=classification_id)
    except ClassificationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{classification_id}/correct", response_model=ClassificationRead)
def correct_classification(
    classification_id: int,
    payload: ClassificationCorrectionCreate,
    db: Session = Depends(get_db),
) -> ClassificationRead:
    """Apply a manual correction to one classification result."""
    try:
        ensure_sqlite_writable()
    except DatabaseWriteUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        return classification_service.correct_classification(
            db=db,
            classification_id=classification_id,
            payload=payload,
        )
    except ClassificationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CategoryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
