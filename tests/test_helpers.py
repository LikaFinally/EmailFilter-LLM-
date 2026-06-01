from __future__ import annotations

from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models.base import Base
from app.models.category import Category
from app.models.email import Email
from app.models.rule import Rule


def create_test_session() -> Session:
    """Create an isolated in-memory database session for tests."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def seed_categories(db: Session) -> dict[str, Category]:
    """Insert the default categories used by the classification pipeline tests."""
    names = [
        "\u5b66\u6821\u901a\u77e5",
        "\u6c42\u804c\u62db\u8058",
        "\u94f6\u884c\u8d22\u52a1",
        "\u8ba2\u9605\u63a8\u5e7f",
        "\u5783\u573e\u53ef\u7591",
        "\u793e\u4ea4",
        "\u4e2a\u4eba\u4e8b\u52a1",
        settings.manual_review_category_name,
    ]
    categories = {
        name: Category(name=name, description=f"{name} test category")
        for name in names
    }
    db.add_all(categories.values())
    db.commit()
    for category in categories.values():
        db.refresh(category)
    return categories


def add_rule(
    db: Session,
    *,
    name: str,
    category_id: int,
    condition_type: str,
    match_method: str,
    condition_value: str,
    weight: int,
    priority: int,
) -> Rule:
    """Insert one rule for unit tests."""
    rule = Rule(
        name=name,
        category_id=category_id,
        condition_type=condition_type,
        match_method=match_method,
        condition_value=condition_value,
        weight=weight,
        priority=priority,
        is_active=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def add_email(
    db: Session,
    *,
    subject: str,
    sender: str,
    receiver: str = "student@example.com",
    body: str,
    attachments: list[str] | None = None,
    ground_truth_category: str | None = None,
    process_status: str = "IMPORTED",
) -> Email:
    """Insert one email for unit tests."""
    email = Email(
        subject=subject,
        sender=sender,
        receiver=receiver,
        body=body,
        attachments=attachments or [],
        ground_truth_category=ground_truth_category,
        received_at=datetime.utcnow(),
        process_status=process_status,
    )
    db.add(email)
    db.commit()
    db.refresh(email)
    return email
