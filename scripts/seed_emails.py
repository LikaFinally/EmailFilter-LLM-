from __future__ import annotations

import _bootstrap  # noqa: F401

from sqlalchemy import select

from app.core.database import SessionLocal, init_db
from app.models.email import Email
from scripts.seed_payloads import EMAIL_SEEDS


def seed_emails() -> int:
    """Insert sample emails if they do not already exist."""
    init_db()
    created = 0

    with SessionLocal() as db:
        existing_signatures = {
            (email.subject, email.sender)
            for email in db.scalars(select(Email).order_by(Email.id))
        }

        for item in EMAIL_SEEDS:
            payload = dict(item)
            ground_truth_category = payload.pop("expected_category", None)
            if not ground_truth_category:
                raise ValueError("Each seed email must define expected_category for evaluation.")
            payload["ground_truth_category"] = ground_truth_category
            signature = (payload["subject"], payload["sender"])
            if signature in existing_signatures:
                continue

            db.add(Email(**payload))
            created += 1

        db.commit()

    return created


if __name__ == "__main__":
    count = seed_emails()
    print(f"Seeded {count} emails.")
