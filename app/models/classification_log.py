from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.email import Email


class ClassificationLog(Base):
    __tablename__ = "classification_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id"), nullable=False, index=True)
    step_name: Mapped[str] = mapped_column(String(100), nullable=False)
    matched_rule_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    score_snapshot: Mapped[dict[str, int] | None] = mapped_column("score_snapshot_json", JSON, nullable=True)
    details: Mapped[dict | None] = mapped_column("details_json", JSON, nullable=True)
    llm_called: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decision_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    email: Mapped["Email"] = relationship(back_populates="logs")
