from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.email import Email
from app.schemas.email import EmailImportBatch


def import_emails(db: Session, payload: EmailImportBatch) -> list[Email]:
    """Persist a batch of emails."""
    items: list[Email] = []
    for item in payload.emails:
        email = Email(
            subject=item.subject,
            sender=item.sender,
            receiver=item.receiver,
            body=item.body,
            attachments=item.attachments,
            ground_truth_category=item.ground_truth_category,
            received_at=item.received_at or datetime.utcnow(),
            process_status=item.process_status.value,
        )
        db.add(email)
        items.append(email)

    db.commit()

    for email in items:
        db.refresh(email)

    return items


def list_emails(db: Session, skip: int = 0, limit: int = 100) -> list[Email]:
    """Return email records ordered by newest id first."""
    stmt = select(Email).order_by(Email.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt))


def get_email(db: Session, email_id: int) -> Email | None:
    """Return one email or None."""
    return db.get(Email, email_id)


def list_emails_by_status(
    db: Session,
    statuses: list[str],
    limit: int | None = None,
) -> list[Email]:
    """Return emails filtered by process status."""
    stmt = (
        select(Email)
        .where(Email.process_status.in_(statuses))
        .order_by(Email.id.asc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))
