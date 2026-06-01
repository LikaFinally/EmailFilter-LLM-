from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ClassificationLogRead(BaseModel):
    id: int
    email_id: int
    step_name: str
    matched_rule_name: str | None
    score_snapshot: dict[str, int] | None
    details: dict | None
    llm_called: bool
    decision_source: str | None
    message: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
