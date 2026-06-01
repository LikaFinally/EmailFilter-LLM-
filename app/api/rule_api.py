from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.database import DatabaseWriteUnavailableError, ensure_sqlite_writable, get_db, rebuild_sqlite_engine
from app.schemas.rule import RuleCreate, RuleDraftRequest, RuleDraftResponse, RuleRead, RuleToggle, RuleUpdate
from app.services import rule_service
from app.services.rule_draft_service import RuleDraftService

router = APIRouter(prefix="/rules", tags=["rules"])
rule_draft_service = RuleDraftService()


@router.get("", response_model=list[RuleRead])
def list_rules(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[RuleRead]:
    """Return rule records."""
    return rule_service.list_rules(db=db, skip=skip, limit=limit)


@router.get("/{rule_id}", response_model=RuleRead)
def get_rule(rule_id: int, db: Session = Depends(get_db)) -> RuleRead:
    """Return one rule by id."""
    rule = rule_service.get_rule(db=db, rule_id=rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    return rule


@router.post("", response_model=RuleRead, status_code=status.HTTP_201_CREATED)
def create_rule(payload: RuleCreate, db: Session = Depends(get_db)) -> RuleRead:
    """Create a rule."""
    _ensure_database_writable()
    try:
        rule = rule_service.create_rule(db=db, payload=payload)
    except rule_service.CategoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rule name already exists",
        ) from exc
    except OperationalError as exc:
        _raise_database_busy(db=db, exc=exc)

    return rule


@router.post("/draft", response_model=RuleDraftResponse)
def draft_rules(payload: RuleDraftRequest, db: Session = Depends(get_db)) -> RuleDraftResponse:
    """Generate rule drafts from natural-language requirements without saving them."""
    return rule_draft_service.generate_drafts(
        db=db,
        messages=payload.messages,
        max_drafts=payload.max_drafts,
    )


@router.put("/{rule_id}", response_model=RuleRead)
def update_rule(rule_id: int, payload: RuleUpdate, db: Session = Depends(get_db)) -> RuleRead:
    """Update a rule."""
    _ensure_database_writable()
    rule = rule_service.get_rule(db=db, rule_id=rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    try:
        return rule_service.update_rule(db=db, rule=rule, payload=payload)
    except rule_service.CategoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rule name already exists",
        ) from exc
    except OperationalError as exc:
        _raise_database_busy(db=db, exc=exc)


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, db: Session = Depends(get_db)) -> None:
    """Delete a rule."""
    _ensure_database_writable()
    rule = rule_service.get_rule(db=db, rule_id=rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    try:
        rule_service.delete_rule(db=db, rule=rule)
    except OperationalError as exc:
        _raise_database_busy(db=db, exc=exc)


@router.patch("/{rule_id}/toggle", response_model=RuleRead)
def toggle_rule(rule_id: int, payload: RuleToggle, db: Session = Depends(get_db)) -> RuleRead:
    """Toggle a rule state."""
    _ensure_database_writable()
    rule = rule_service.get_rule(db=db, rule_id=rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    try:
        return rule_service.toggle_rule(db=db, rule=rule, is_active=payload.is_active)
    except OperationalError as exc:
        _raise_database_busy(db=db, exc=exc)


def _raise_database_busy(db: Session, exc: OperationalError) -> None:
    db.rollback()
    rebuild_sqlite_engine()
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            "Database write failed. Please retry after the SQLite connection has been refreshed; "
            "if this keeps happening, stop duplicate Uvicorn processes and restart the service."
        ),
    ) from exc


def _ensure_database_writable() -> None:
    try:
        ensure_sqlite_writable()
    except DatabaseWriteUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
