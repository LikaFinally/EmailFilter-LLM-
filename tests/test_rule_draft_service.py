from __future__ import annotations

import unittest
from unittest.mock import patch

from app.schemas.rule import RuleDraftMessage
from app.services.rule_draft_service import RuleDraftGenerationResult, RuleDraftService
from tests.test_helpers import create_test_session, seed_categories


class RuleDraftServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = create_test_session()
        seed_categories(self.db)
        self.service = RuleDraftService()

    def tearDown(self) -> None:
        self.db.close()

    def test_mock_rule_draft_generation_returns_reviewable_drafts(self) -> None:
        with patch.dict("os.environ", {"LLM_ENABLED": "false"}, clear=True):
            result = self.service.generate_drafts(
                self.db,
                messages=[
                    RuleDraftMessage(
                        role="user",
                        content="请帮我创建一个学校通知规则，匹配发件人域名 campus.edu.cn，主题包含“选课通知”。",
                    )
                ],
                max_drafts=3,
            )

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)
        self.assertTrue(result.drafts)
        self.assertEqual(result.drafts[0].target_category, "学校通知")

    def test_incomplete_real_configuration_falls_back_to_mock(self) -> None:
        with patch.dict("os.environ", {"LLM_ENABLED": "true"}, clear=True):
            result = self.service.generate_drafts(
                self.db,
                messages=[RuleDraftMessage(role="user", content="创建求职招聘规则")],
                max_drafts=2,
            )

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)
        self.assertIn("配置不完整", result.assistant_message)

    def test_normalize_drafts_accepts_common_real_llm_aliases(self) -> None:
        category_map = {category.name: category for category in self.service._list_active_categories(self.db)}
        raw_drafts = [
            {
                "target_category": "学校通知",
                "condition_type": "邮件主题",
                "match_method": "包含",
                "condition_value": "选课通知",
                "weight": 8,
                "priority": 10,
                "notes": "中文字段别名",
            },
            {
                "category": "学校通知类",
                "field": "SUBJECT",
                "method": "CONTAINS",
                "value": "教务通知",
                "score": 7,
                "order": 20,
                "description": "大写英文别名",
            },
        ]

        drafts = self.service._normalize_drafts(
            raw_drafts=raw_drafts,
            category_map=category_map,
            max_drafts=5,
        )

        self.assertEqual(len(drafts), 2)
        self.assertEqual(drafts[0].target_category, "学校通知")
        self.assertEqual(drafts[0].condition_type.value, "subject")
        self.assertEqual(drafts[0].match_method.value, "contains")
        self.assertEqual(drafts[1].condition_value, "教务通知")

    def test_real_mode_falls_back_when_real_response_has_no_usable_drafts(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "LLM_ENABLED": "true",
                "LLM_BASE_URL": "https://example.com/v1",
                "LLM_API_KEY": "test-key",
                "LLM_MODEL": "test-model",
            },
            clear=True,
        ):
            with patch.object(
                self.service,
                "_generate_real",
                return_value=RuleDraftGenerationResult(
                    assistant_message="模型已返回说明，但没有产出结构化草稿。",
                    drafts=[],
                    mode="real",
                    llm_used=True,
                    raw_response={"drafts": []},
                ),
            ):
                result = self.service.generate_drafts(
                    self.db,
                    messages=[RuleDraftMessage(role="user", content="创建学校通知规则")],
                    max_drafts=2,
                )

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)
        self.assertTrue(result.drafts)
        self.assertIn("未生成可回填的结构化草稿", result.assistant_message)


if __name__ == "__main__":
    unittest.main()
