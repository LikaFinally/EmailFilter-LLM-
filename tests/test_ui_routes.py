from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from main import app


class UIRoutesTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_ui_home_renders_chinese_overview(self) -> None:
        response = self.client.get("/ui")
        self.assertEqual(response.status_code, 200)
        self.assertIn("系统概览", response.text)

    def test_ui_email_detail_renders_chinese_detail_shell(self) -> None:
        response = self.client.get("/ui/emails/1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("邮件详情", response.text)

    def test_ui_email_list_renders_filter_controls(self) -> None:
        response = self.client.get("/ui/emails")
        self.assertEqual(response.status_code, 200)
        self.assertIn("筛选条件", response.text)
        self.assertIn("分类来源", response.text)

    def test_ui_rules_renders_chinese_rule_management(self) -> None:
        response = self.client.get("/ui/rules")
        self.assertEqual(response.status_code, 200)
        self.assertIn("规则管理", response.text)

    def test_ui_rule_create_renders_chinese_rule_creation_page(self) -> None:
        response = self.client.get("/ui/rules/new")
        self.assertEqual(response.status_code, 200)
        self.assertIn("新建规则", response.text)
