from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import ProcessStatus


class EmailImportItem(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    sender: str = Field(min_length=1, max_length=255)
    receiver: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    attachments: list[str] = Field(default_factory=list)
    ground_truth_category: str | None = Field(default=None, max_length=100)
    received_at: datetime | None = None
    process_status: ProcessStatus = ProcessStatus.IMPORTED


class EmailImportBatch(BaseModel):
    emails: list[EmailImportItem] = Field(min_length=1)


class EmailRead(BaseModel):
    id: int
    subject: str
    sender: str
    receiver: str
    body: str
    attachments: list[str]
    ground_truth_category: str | None = None
    received_at: datetime
    process_status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EmailImportResponse(BaseModel):
    imported_count: int
    items: list[EmailRead]


class IMAPImportRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=100)


class IMAPImportResponse(BaseModel):
    mailbox: str
    requested_limit: int
    imported_count: int
    items: list[EmailRead]


class BatchClassificationRequest(BaseModel):
    statuses: list[str] | None = None
    limit: int | None = Field(default=None, ge=1, le=1000)


class BatchClassificationItem(BaseModel):
    email_id: int
    classification_id: int | None = None
    category_name: str | None = None
    source: str | None = None
    process_status: str
    error: str | None = None


class BatchClassificationResponse(BaseModel):
    requested_statuses: list[str]
    processed_count: int
    failed_count: int
    items: list[BatchClassificationItem]


class EmailTraceRead(BaseModel):
    email: dict
    classification: dict | None
    matched_rules: list[dict]
    rule_evaluation: dict | None
    conflict_detection: dict | None
    llm_result: dict | None
    final_decision: dict | None
    manual_corrections: list[dict]
    logs: list[dict]
