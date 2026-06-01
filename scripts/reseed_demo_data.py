from __future__ import annotations

import _bootstrap  # noqa: F401

from scripts.reset_db import reset_database
from scripts.seed_categories import seed_categories
from scripts.seed_emails import seed_emails
from scripts.seed_rules import seed_rules


def reseed_demo_data() -> tuple[int, int, int]:
    """Reset the database and reload the fixed demo dataset."""
    reset_database()
    categories = seed_categories()
    rules = seed_rules()
    emails = seed_emails()
    return categories, rules, emails


if __name__ == "__main__":
    categories, rules, emails = reseed_demo_data()
    print(
        "Demo data reseeded successfully: "
        f"{categories} categories, {rules} rules, {emails} emails."
    )
