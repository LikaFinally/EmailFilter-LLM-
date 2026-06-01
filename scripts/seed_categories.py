from __future__ import annotations

import _bootstrap  # noqa: F401

from sqlalchemy import select

from app.core.database import SessionLocal, init_db
from app.models.category import Category
from scripts.seed_payloads import CATEGORY_SEEDS


def seed_categories() -> int:
    """Insert the built-in categories if they do not already exist."""
    init_db()
    created = 0

    with SessionLocal() as db:
        existing_names = set(db.scalars(select(Category.name)))

        for item in CATEGORY_SEEDS:
            if item["name"] in existing_names:
                continue

            db.add(Category(**item))
            created += 1

        db.commit()

    return created


if __name__ == "__main__":
    count = seed_categories()
    print(f"Seeded {count} categories.")
