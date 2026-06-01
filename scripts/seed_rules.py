from __future__ import annotations

import _bootstrap  # noqa: F401

from sqlalchemy import select

from app.core.database import SessionLocal, init_db
from app.models.category import Category
from app.models.rule import Rule
from scripts.seed_categories import seed_categories
from scripts.seed_payloads import RULE_SEEDS


def seed_rules() -> int:
    """Insert built-in rules if they do not already exist."""
    init_db()
    seed_categories()
    created = 0

    with SessionLocal() as db:
        existing_names = set(db.scalars(select(Rule.name)))
        category_map = {
            category.name: category.id
            for category in db.scalars(select(Category).order_by(Category.id))
        }

        for item in RULE_SEEDS:
            if item["name"] in existing_names:
                continue

            payload = dict(item)
            category_name = payload.pop("category_name")
            payload["category_id"] = category_map[category_name]
            db.add(Rule(**payload))
            created += 1

        db.commit()

    return created


if __name__ == "__main__":
    count = seed_rules()
    print(f"Seeded {count} rules.")
