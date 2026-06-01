import _bootstrap  # noqa: F401

from scripts.seed_categories import seed_categories
from scripts.seed_emails import seed_emails
from scripts.seed_rules import seed_rules


if __name__ == "__main__":
    categories = seed_categories()
    rules = seed_rules()
    emails = seed_emails()
    print(f"Seed complete: {categories} categories, {rules} rules, {emails} emails.")
