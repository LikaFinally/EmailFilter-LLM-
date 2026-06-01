from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.category import Category
    from app.models.email import Email


class ManualCorrection(Base):
    __tablename__ = "manual_corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    email_id: Mapped[int] = mapped_column(ForeignKey("emails.id"), nullable=False, index=True)
    original_category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    corrected_category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    email: Mapped["Email"] = relationship(back_populates="manual_corrections")
    original_category: Mapped["Category"] = relationship(
        back_populates="original_corrections",
        foreign_keys=[original_category_id],
    )
    corrected_category: Mapped["Category"] = relationship(
        back_populates="corrected_corrections",
        foreign_keys=[corrected_category_id],
    )
