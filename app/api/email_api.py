from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import (
    DatabaseWriteUnavailableError,
    SessionLocal,
    ensure_sqlite_writable,
    get_db,
    rebuild_sqlite_engine,
)
from app.schemas.classification import ClassificationRead
from app.schemas.email import (
    BatchClassificationRequest,
    BatchClassificationResponse,
    IMAPImportRequest,
    IMAPImportResponse,
    EmailTraceRead,
    EmailImportBatch,
    EmailImportResponse,
    EmailRead,
)
from app.services import email_service
from app.services.imap_service import IMAPConfigurationError, IMAPService, IMAPServiceError
from app.services.classification_service import (
    BatchClassificationOutcome,
    CategoryNotFoundError,
    ClassificationService,
    EmailNotFoundError,
)

router = APIRouter(prefix="/emails", tags=["emails"])
classification_service = ClassificationService()
imap_service = IMAPService()


@router.post("/import", response_model=EmailImportResponse, status_code=status.HTTP_201_CREATED)
def import_emails(payload: EmailImportBatch, db: Session = Depends(get_db)) -> EmailImportResponse:
    """Import one or more emails."""
    emails = email_service.import_emails(db=db, payload=payload)
    return EmailImportResponse(imported_count=len(emails), items=emails)


@router.post("/import/imap", response_model=IMAPImportResponse, status_code=status.HTTP_201_CREATED)
def import_emails_from_imap(
    payload: IMAPImportRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> IMAPImportResponse:
    """Import the most recent emails from the configured IMAP mailbox in read-only mode."""
    request_payload = payload or IMAPImportRequest()
    try:
        result = imap_service.import_recent_emails(db=db, limit=request_payload.limit)
    except IMAPConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except IMAPServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return IMAPImportResponse(
        mailbox=result.mailbox,
        requested_limit=result.requested_limit,
        imported_count=len(result.items),
        items=result.items,
    )


@router.get("", response_model=list[EmailRead])
def list_emails(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[EmailRead]:
    """Return imported emails."""
    return email_service.list_emails(db=db, skip=skip, limit=limit)


@router.post("/classify/batch", response_model=BatchClassificationResponse)
def classify_emails_batch(
    payload: BatchClassificationRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> BatchClassificationResponse:
    """Run classification for all pending emails or the provided status list."""
    _ensure_database_writable()
    request_payload = payload or BatchClassificationRequest()
    statuses = request_payload.statuses
    outcomes = classification_service.classify_pending_emails(
        db=db,
        statuses=statuses,
        limit=request_payload.limit,
    )
    failed_count = sum(1 for item in outcomes if item.error is not None)
    return BatchClassificationResponse(
        requested_statuses=statuses or list(settings.pending_classification_statuses),
        processed_count=len(outcomes) - failed_count,
        failed_count=failed_count,
        items=[
            _serialize_batch_outcome(item)
            for item in outcomes
        ],
    )


@router.get("/{email_id}", response_model=EmailRead)
def get_email(email_id: int, db: Session = Depends(get_db)) -> EmailRead:
    """Return one email by id."""
    email = email_service.get_email(db=db, email_id=email_id)
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    return email


@router.post("/{email_id}/classify", response_model=ClassificationRead)
def classify_email(email_id: int, db: Session = Depends(get_db)) -> ClassificationRead:
    """Run the current classification pipeline for one email."""
    _ensure_database_writable()
    try:
        return classification_service.classify_email(db=db, email_id=email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CategoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OperationalError as exc:
        db.rollback()
        rebuild_sqlite_engine()
        _ensure_database_writable(rebuild_if_needed=False)
        retry_db = SessionLocal()
        try:
            return classification_service.classify_email(db=retry_db, email_id=email_id)
        except OperationalError as retry_exc:
            retry_db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database write failed after rebuilding the SQLite engine. "
                    "Please stop duplicate Uvicorn processes and restart the service. "
                    f"Original error: {retry_exc}"
                ),
            ) from retry_exc
        finally:
            retry_db.close()


@router.get("/{email_id}/trace", response_model=EmailTraceRead)
def get_email_trace(email_id: int, db: Session = Depends(get_db)) -> EmailTraceRead:
    """Export the full classification trace for one email."""
    try:
        return classification_service.export_email_trace(db=db, email_id=email_id)
    except EmailNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


def _serialize_batch_outcome(item: BatchClassificationOutcome) -> dict:
    return {
        "email_id": item.email_id,
        "classification_id": item.classification_id,
        "category_name": item.category_name,
        "source": item.source,
        "process_status": item.process_status,
        "error": item.error,
    }


def _ensure_database_writable(*, rebuild_if_needed: bool = True) -> None:
    try:
        ensure_sqlite_writable(rebuild_if_needed=rebuild_if_needed)
    except DatabaseWriteUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
