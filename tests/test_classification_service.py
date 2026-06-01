from __future__ import annotations

import unittest

from sqlalchemy import select

from app.core.config import settings
from app.models.manual_correction import ManualCorrection
from app.services.classification_service import ClassificationService
from tests.test_helpers import add_email, add_rule, create_test_session, seed_categories


class ClassificationServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = create_test_session()
        self.categories = seed_categories(self.db)
        self.service = ClassificationService()

    def tearDown(self) -> None:
        self.db.close()

    def test_rule_path_classifies_email_without_llm(self) -> None:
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
            name="school-subject",
            category_id=self.categories["学校通知"].id,
            condition_type="subject",
            match_method="contains",
            condition_value="选课",
            weight=8,
            priority=20,
        )

        email = add_email(
            self.db,
            subject="选课通知",
            sender="jw@campus.edu.cn",
            body="教务处提醒：请尽快完成课程确认。",
        )

        classification = self.service.classify_email(self.db, email.id)
        logs = self.service.log_service.list_email_logs(self.db, email.id)

        self.assertEqual(classification.source, "RULE")
        self.assertEqual(classification.category_name, "学校通知")
        self.assertEqual(classification.email.process_status, "CLASSIFIED")
        self.assertIn("FINAL_DECISION", [item.step_name for item in logs])

    def test_no_rule_hit_can_use_mock_llm_result(self) -> None:
        email = add_email(
            self.db,
            subject="火车票订单出票成功",
            sender="service@trip.com",
            body="您的火车票已出票，请查看订单详情。",
        )

        classification = self.service.classify_email(self.db, email.id)

        self.assertEqual(classification.source, "LLM")
        self.assertEqual(classification.category_name, "个人事务")
        self.assertEqual(classification.email.process_status, "CLASSIFIED")

    def test_unstable_rule_result_can_fall_back_to_hybrid(self) -> None:
        add_rule(
            self.db,
            name="school-notice",
            category_id=self.categories["学校通知"].id,
            condition_type="subject",
            match_method="contains",
            condition_value="通知",
            weight=4,
            priority=10,
        )
        add_rule(
            self.db,
            name="job-company-domain",
            category_id=self.categories["求职招聘"].id,
            condition_type="sender",
            match_method="domain",
            condition_value="company.com",
            weight=4,
            priority=20,
        )

        email = add_email(
            self.db,
            subject="面试通知",
            sender="hr@company.com",
            body="HR 邀请你参加下一轮面试。",
        )

        classification = self.service.classify_email(self.db, email.id)

        self.assertEqual(classification.source, "HYBRID")
        self.assertEqual(classification.category_name, "求职招聘")

    def test_batch_classification_processes_pending_emails(self) -> None:
        email_one = add_email(
            self.db,
            subject="火车票订单出票成功",
            sender="service@trip.com",
            body="您的火车票已出票，请查看订单详情。",
        )
        email_two = add_email(
            self.db,
            subject="会员日限时优惠",
            sender="promo@shop.com",
            body="限时优惠立即开始。",
        )

        outcomes = self.service.classify_pending_emails(self.db)

        self.assertEqual({item.email_id for item in outcomes}, {email_one.id, email_two.id})
        self.assertTrue(all(item.error is None for item in outcomes))

    def test_manual_correction_updates_classification(self) -> None:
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
        email = add_email(
            self.db,
            subject="学院通知",
            sender="notice@campus.edu.cn",
            body="请及时查看学院公告。",
        )
        classification = self.service.classify_email(self.db, email.id)

        corrected = self.service.correct_classification(
            self.db,
            classification.id,
            payload=self._correction_payload(),
        )
        corrections = list(self.db.scalars(select(ManualCorrection)))

        self.assertEqual(corrected.source, "MANUAL")
        self.assertEqual(corrected.category_name, settings.manual_review_category_name)
        self.assertEqual(len(corrections), 1)

    def test_export_email_trace_contains_core_sections(self) -> None:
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
        email = add_email(
            self.db,
            subject="学院通知",
            sender="notice@campus.edu.cn",
            body="请及时查看学院公告。",
            ground_truth_category="学校通知",
        )
        self.service.classify_email(self.db, email.id)

        trace = self.service.export_email_trace(self.db, email.id)

        self.assertEqual(trace["email"]["ground_truth_category"], "学校通知")
        self.assertIsNotNone(trace["classification"])
        self.assertTrue(trace["matched_rules"])
        self.assertIsNotNone(trace["rule_evaluation"])
        self.assertIsNotNone(trace["conflict_detection"])
        self.assertTrue(trace["logs"])

    def _correction_payload(self):
        from app.schemas.classification import ClassificationCorrectionCreate

        return ClassificationCorrectionCreate(
            corrected_category_id=self.categories[settings.manual_review_category_name].id,
            reasoning="manual review requested in test",
        )


if __name__ == "__main__":
    unittest.main()
