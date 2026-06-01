from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import ConditionType, MatchMethod


class RuleBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category_id: int = Field(gt=0)
    condition_type: ConditionType
    match_method: MatchMethod
    condition_value: str = Field(min_length=1, max_length=255)
    weight: int = Field(default=1, ge=1, le=20)
    priority: int = Field(default=100, ge=0, le=9999)
    is_active: bool = True
    notes: str | None = None


class RuleCreate(RuleBase):
    pass


class RuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category_id: int | None = Field(default=None, gt=0)
    condition_type: ConditionType | None = None
    match_method: MatchMethod | None = None
    condition_value: str | None = Field(default=None, min_length=1, max_length=255)
    weight: int | None = Field(default=None, ge=1, le=20)
    priority: int | None = Field(default=None, ge=0, le=9999)
    is_active: bool | None = None
    notes: str | None = None


class RuleToggle(BaseModel):
    is_active: bool


class RuleDraftMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class RuleDraftRequest(BaseModel):
    messages: list[RuleDraftMessage] = Field(min_length=1, max_length=20)
    max_drafts: int = Field(default=3, ge=1, le=5)


class RuleDraftItem(BaseModel):
    target_category: str = Field(min_length=1, max_length=100)
    category_id: int | None = Field(default=None, gt=0)
    condition_type: ConditionType
    match_method: MatchMethod
    condition_value: str = Field(min_length=1, max_length=255)
    weight: int = Field(ge=1, le=20)
    priority: int = Field(ge=0, le=9999)
    notes: str | None = None


class RuleDraftResponse(BaseModel):
    assistant_message: str
    drafts: list[RuleDraftItem]
    mode: str
    llm_used: bool
    raw_response: dict | str | None = None


class RuleRead(RuleBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
