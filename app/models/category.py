from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.classification import Classification
    from app.models.manual_correction import ManualCorrection
    from app.models.rule import Rule


class Category(TimestampMixin, Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    rules: Mapped[list["Rule"]] = relationship(back_populates="category")
    classifications: Mapped[list["Classification"]] = relationship(back_populates="category")
    original_corrections: Mapped[list["ManualCorrection"]] = relationship(
        back_populates="original_category",
        foreign_keys="ManualCorrection.original_category_id",
    )
    corrected_corrections: Mapped[list["ManualCorrection"]] = relationship(
        back_populates="corrected_category",
        foreign_keys="ManualCorrection.corrected_category_id",
    )
