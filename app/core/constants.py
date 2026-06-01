from __future__ import annotations

from enum import Enum


class ConditionType(str, Enum):
    SENDER = "sender"
    SUBJECT = "subject"
    BODY = "body"
    ATTACHMENT = "attachment"


class MatchMethod(str, Enum):
    CONTAINS = "contains"
    EXACT = "exact"
    REGEX = "regex"
    DOMAIN = "domain"


class ClassificationSource(str, Enum):
    RULE = "RULE"
    LLM = "LLM"
    HYBRID = "HYBRID"
    MANUAL = "MANUAL"


class ProcessStatus(str, Enum):
    NEW = "NEW"
    IMPORTED = "IMPORTED"
    CLASSIFIED = "CLASSIFIED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class LogStep(str, Enum):
    RULE_MATCH = "RULE_MATCH"
    RULE_EVALUATION = "RULE_EVALUATION"
    CONFLICT_CHECK = "CONFLICT_CHECK"
    LLM_DECISION = "LLM_DECISION"
    FINAL_DECISION = "FINAL_DECISION"
    MANUAL_CORRECTION = "MANUAL_CORRECTION"
