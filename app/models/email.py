from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ProcessStatus
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.classification import Classification
    from app.models.classification_log import ClassificationLog
    from app.models.manual_correction import ManualCorrection


class Email(TimestampMixin, Base):
    __tablename__ = "emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    sender: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    receiver: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    attachments: Mapped[list[str]] = mapped_column("attachments_json", JSON, default=list, nullable=False)
    ground_truth_category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    process_status: Mapped[str] = mapped_column(
        String(50),
        default=ProcessStatus.IMPORTED.value,
        nullable=False,
        index=True,
    )

    classification: Mapped["Classification | None"] = relationship(
        back_populates="email",
        uselist=False,
    )
    logs: Mapped[list["ClassificationLog"]] = relationship(back_populates="email")
    manual_corrections: Mapped[list["ManualCorrection"]] = relationship(back_populates="email")
