from __future__ import annotations

import unittest

from app.services.rule_engine import RuleEngine
from tests.test_helpers import add_email, add_rule, create_test_session, seed_categories


class RuleEngineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = create_test_session()
        self.categories = seed_categories(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_rule_engine_supports_multiple_match_methods_and_fields(self) -> None:
        add_rule(
            self.db,
            name="school-domain",
            category_id=self.categories["学校通知"].id,
            condition_type="sender",
            match_method="domain",
            condition_value="edu.cn",
            weight=8,
            priority=10,
        )
        add_rule(
            self.db,
            name="job-exact-subject",
            category_id=self.categories["求职招聘"].id,
            condition_type="subject",
            match_method="exact",
            condition_value="Exact Match",
            weight=5,
            priority=20,
        )
        add_rule(
            self.db,
            name="finance-regex-body",
            category_id=self.categories["银行财务"].id,
            condition_type="body",
            match_method="regex",
            condition_value=r"account\s+\d+",
            weight=6,
            priority=30,
        )
        add_rule(
            self.db,
            name="personal-attachment",
            category_id=self.categories["个人事务"].id,
            condition_type="attachment",
            match_method="contains",
            condition_value="ticket",
            weight=9,
            priority=40,
        )

        email = add_email(
            self.db,
            subject="Exact Match",
            sender="notice@campus.edu.cn",
            body="account 12345 has been created.",
            attachments=["train-ticket.pdf"],
        )

        result = RuleEngine(self.db).evaluate_email(email=email)
        matched_names = {hit.rule_name for hit in result.matched_rules}

        self.assertSetEqual(
            matched_names,
            {"school-domain", "job-exact-subject", "finance-regex-body", "personal-attachment"},
        )
        self.assertEqual(result.top_category_name, "个人事务")
        self.assertEqual(result.top_score, 9)


if __name__ == "__main__":
    unittest.main()
