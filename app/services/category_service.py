from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryUpdate


def list_categories(db: Session, skip: int = 0, limit: int = 100) -> list[Category]:
    """Return category records ordered by id."""
    stmt = select(Category).order_by(Category.id).offset(skip).limit(limit)
    return list(db.scalars(stmt))


def get_category(db: Session, category_id: int) -> Category | None:
    """Return one category or None."""
    return db.get(Category, category_id)


def create_category(db: Session, payload: CategoryCreate) -> Category:
    """Create and persist one category."""
    category = Category(**payload.model_dump())
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def update_category(db: Session, category: Category, payload: CategoryUpdate) -> Category:
    """Update a category with provided fields."""
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(category, field, value)
    db.commit()
    db.refresh(category)
    return category
