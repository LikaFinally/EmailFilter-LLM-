from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ClassificationRead(BaseModel):
    id: int
    email_id: int
    category_id: int
    category_name: str | None = None
    confidence: float
    source: str
    reasoning: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ClassificationCorrectionCreate(BaseModel):
    corrected_category_id: int = Field(gt=0)
    reasoning: str | None = None


class ManualCorrectionRead(BaseModel):
    id: int
    email_id: int
    original_category_id: int
    corrected_category_id: int
    reasoning: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
