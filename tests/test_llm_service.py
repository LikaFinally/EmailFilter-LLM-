from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.core.config import load_project_env
from app.services.llm_service import LLMEmailSummary, LLMRequestPayload, LLMService


class LLMServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.service = LLMService()
        self.payload = LLMRequestPayload(
            email_summary=LLMEmailSummary(
                sender="notice@example.com",
                subject="\u706b\u8f66\u7968\u8ba2\u5355\u5df2\u51fa\u7968",
                body_summary="\u60a8\u7684\u706b\u8f66\u7968\u5df2\u51fa\u7968\uff0c\u8bf7\u67e5\u770b\u8ba2\u5355\u8be6\u60c5\u3002",
                attachment_summary="ticket.pdf",
            ),
            candidate_categories=[
                "\u5b66\u6821\u901a\u77e5",
                "\u6c42\u804c\u62db\u8058",
                "\u94f6\u884c\u8d22\u52a1",
                "\u8ba2\u9605\u63a8\u5e7f",
                "\u5783\u573e\u53ef\u7591",
                "\u793e\u4ea4",
                "\u4e2a\u4eba\u4e8b\u52a1",
                "\u5f85\u4eba\u5de5\u5ba1\u6838",
            ],
            matched_rule_summary=[],
            score_snapshot={},
        )

    def test_mock_mode_when_disabled(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            result = self.service.classify(self.payload)

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)

    def test_missing_real_configuration_falls_back_to_mock(self) -> None:
        with patch.dict("os.environ", {"LLM_ENABLED": "true"}, clear=True):
            result = self.service.classify(self.payload)

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)
        self.assertIn("Missing fields", result.reasoning)
        self.assertEqual(
            result.raw_response["fallback_context"]["missing_fields"],
            ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"],
        )

    def test_real_mode_parses_openai_compatible_response(self) -> None:
        fake_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "suggested_category": "\u4e2a\u4eba\u4e8b\u52a1",
                                "confidence": 0.88,
                                "reasoning": "The email clearly describes a personal travel booking.",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }

        class FakeHTTPResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return json.dumps(fake_response, ensure_ascii=False).encode("utf-8")

        with patch.dict(
            "os.environ",
            {
                "LLM_ENABLED": "true",
                "LLM_BASE_URL": "https://example.com/v1",
                "LLM_API_KEY": "test-key",
                "LLM_MODEL": "test-model",
                "LLM_TIMEOUT": "10",
            },
            clear=True,
        ):
            with patch("app.services.llm_service.request.urlopen", return_value=FakeHTTPResponse()):
                result = self.service.classify(self.payload)

        self.assertEqual(result.mode, "real")
        self.assertTrue(result.llm_used)
        self.assertTrue(result.clear_decision)
        self.assertEqual(result.suggested_category, "\u4e2a\u4eba\u4e8b\u52a1")

    def test_real_mode_failure_falls_back_to_mock_with_context(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "LLM_ENABLED": "true",
                "LLM_BASE_URL": "https://example.com/v1",
                "LLM_API_KEY": "test-key",
                "LLM_MODEL": "test-model",
                "LLM_TIMEOUT": "10",
            },
            clear=True,
        ):
            with patch(
                "app.services.llm_service.request.urlopen",
                side_effect=TimeoutError("timed out"),
            ):
                result = self.service.classify(self.payload)

        self.assertEqual(result.mode, "mock")
        self.assertFalse(result.llm_used)
        self.assertIn("fell back to mock mode", result.reasoning)
        self.assertEqual(result.raw_response["fallback_context"]["requested_mode"], "real")
        self.assertEqual(result.raw_response["fallback_context"]["timeout"], 10.0)

    def test_load_project_env_reads_dotenv_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_file = Path(tmp_dir) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "LLM_ENABLED=true",
                        "LLM_BASE_URL=https://example.com/v1",
                        "LLM_MODEL=test-model",
                        "EMAIL_ADDRESS=demo@example.com",
                        "IMAP_HOST=imap.example.com",
                        "SMTP_HOST=smtp.example.com",
                    ]
                ),
                encoding="utf-8",
            )

            with patch.dict("os.environ", {}, clear=True):
                load_project_env(env_file)
                self.assertEqual(os.environ["LLM_ENABLED"], "true")
                self.assertEqual(os.environ["LLM_BASE_URL"], "https://example.com/v1")
                self.assertEqual(os.environ["EMAIL_ADDRESS"], "demo@example.com")
                self.assertEqual(os.environ["IMAP_HOST"], "imap.example.com")
                self.assertEqual(os.environ["SMTP_HOST"], "smtp.example.com")


if __name__ == "__main__":
    unittest.main()
