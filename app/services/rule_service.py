from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.rule import Rule
from app.schemas.rule import RuleCreate, RuleUpdate


class CategoryNotFoundError(ValueError):
    """Raised when a rule references a missing category."""


def list_rules(db: Session, skip: int = 0, limit: int = 100) -> list[Rule]:
    """Return rule records ordered by priority and id."""
    stmt = select(Rule).order_by(Rule.priority.asc(), Rule.id.asc()).offset(skip).limit(limit)
    return list(db.scalars(stmt))


def get_rule(db: Session, rule_id: int) -> Rule | None:
    """Return one rule or None."""
    return db.get(Rule, rule_id)


def create_rule(db: Session, payload: RuleCreate) -> Rule:
    """Create and persist one rule."""
    _ensure_category_exists(db=db, category_id=payload.category_id)
    rule = Rule(**_normalize_rule_payload(payload.model_dump()))
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def update_rule(db: Session, rule: Rule, payload: RuleUpdate) -> Rule:
    """Update a rule with provided fields."""
    data = payload.model_dump(exclude_unset=True)
    if "category_id" in data:
        _ensure_category_exists(db=db, category_id=data["category_id"])

    normalized = _normalize_rule_payload(data)
    for field, value in normalized.items():
        setattr(rule, field, value)

    db.commit()
    db.refresh(rule)
    return rule


def delete_rule(db: Session, rule: Rule) -> None:
    """Delete one rule."""
    db.delete(rule)
    db.commit()


def toggle_rule(db: Session, rule: Rule, is_active: bool) -> Rule:
    """Switch the rule state."""
    rule.is_active = is_active
    db.commit()
    db.refresh(rule)
    return rule


def _ensure_category_exists(db: Session, category_id: int) -> None:
    if db.get(Category, category_id) is None:
        raise CategoryNotFoundError(f"Category {category_id} does not exist")


def _normalize_rule_payload(data: dict) -> dict:
    """Convert enum fields into plain strings before persisting."""
    normalized = dict(data)
    if "condition_type" in normalized and normalized["condition_type"] is not None:
        normalized["condition_type"] = normalized["condition_type"].value
    if "match_method" in normalized and normalized["match_method"] is not None:
        normalized["match_method"] = normalized["match_method"].value
    return normalized
