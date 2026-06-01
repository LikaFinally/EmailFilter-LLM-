from __future__ import annotations

from dataclasses import dataclass
import json
import re
import socket
from typing import Any
from urllib import error, request

from app.core.config import settings
from app.models.email import Email
from app.services.rule_engine import RuleEvaluationResult


@dataclass(slots=True)
class LLMEmailSummary:
    sender: str
    subject: str
    body_summary: str
    attachment_summary: str


@dataclass(slots=True)
class LLMRequestPayload:
    email_summary: LLMEmailSummary
    candidate_categories: list[str]
    matched_rule_summary: list[str]
    score_snapshot: dict[str, int]


@dataclass(slots=True)
class LLMResult:
    suggested_category: str | None
    confidence: float
    reasoning: str
    raw_response: dict[str, Any] | str | None
    llm_used: bool
    clear_decision: bool
    mode: str


@dataclass(slots=True)
class ClassificationDecision:
    category_id: int
    category_name: str
    confidence: float
    source: str
    reasoning: str


class LLMService:
    """Provide a real LLM call with automatic mock fallback."""

    _keyword_map: dict[str, tuple[str, ...]] = {
        "\u5b66\u6821\u901a\u77e5": (
            "\u6559\u52a1",
            "\u9009\u8bfe",
            "\u5b66\u9662",
            "\u7b54\u8fa9",
            "\u8bfe\u7a0b",
            "\u6821\u56ed",
            "\u7814\u7a76\u751f",
            "\u5b66\u6821",
        ),
        "\u6c42\u804c\u62db\u8058": (
            "\u9762\u8bd5",
            "offer",
            "hr",
            "\u7b14\u8bd5",
            "\u62db\u8058",
            "\u5c97\u4f4d",
            "\u7b80\u5386",
        ),
        "\u94f6\u884c\u8d22\u52a1": (
            "\u8d26\u5355",
            "\u4fe1\u7528\u5361",
            "\u8fd8\u6b3e",
            "\u94f6\u884c",
            "\u652f\u4ed8",
            "\u56de\u5355",
            "\u79ef\u5206",
            "\u7a0e",
        ),
        "\u8ba2\u9605\u63a8\u5e7f": (
            "unsubscribe",
            "newsletter",
            "\u4fc3\u9500",
            "\u66f4\u65b0",
            "\u4f18\u60e0",
            "\u4f1a\u5458",
            "\u6d3b\u52a8",
            "\u8ba2\u9605",
        ),
        "\u5783\u573e\u53ef\u7591": (
            "\u4e2d\u5956",
            "\u5956\u91d1",
            "\u70b9\u51fb\u94fe\u63a5",
            "\u94fe\u63a5",
            "\u9a8c\u8bc1\u8d26\u6237",
            "\u51bb\u7ed3",
            "\u98ce\u9669",
            "\u9a8c\u8bc1\u7801",
            "\u8865\u8d34",
        ),
        "\u793e\u4ea4": (
            "linkedin",
            "\u8bc4\u8bba",
            "\u597d\u53cb\u7533\u8bf7",
            "\u79c1\u4fe1",
            "\u70b9\u8d5e",
            "\u52a8\u6001",
            "\u5173\u6ce8",
        ),
        "\u4e2a\u4eba\u4e8b\u52a1": (
            "\u706b\u8f66\u7968",
            "\u673a\u7968",
            "\u9152\u5e97",
            "\u8ba2\u5355",
            "\u5165\u4f4f",
            "\u53d1\u8d27",
            "\u51fa\u884c",
            "\u7968",
        ),
    }

    def build_request_payload(
        self,
        email: Email,
        candidate_categories: list[str],
        rule_result: RuleEvaluationResult,
    ) -> LLMRequestPayload:
        """Build a normalized LLM request from the current classification context."""
        body_summary = email.body.strip()
        if len(body_summary) > settings.llm_body_summary_length:
            body_summary = f"{body_summary[:settings.llm_body_summary_length].strip()}..."

        attachment_summary = ", ".join(email.attachments or []) or "None"
        matched_rule_summary = [
            f"{hit.rule_name} -> {hit.category_name} (+{hit.weight})"
            for hit in rule_result.matched_rules
        ]

        return LLMRequestPayload(
            email_summary=LLMEmailSummary(
                sender=email.sender,
                subject=email.subject,
                body_summary=body_summary,
                attachment_summary=attachment_summary,
            ),
            candidate_categories=candidate_categories,
            matched_rule_summary=matched_rule_summary,
            score_snapshot=rule_result.score_snapshot(),
        )

    def classify(self, payload: LLMRequestPayload) -> LLMResult:
        """Route to real mode when configured, otherwise use deterministic mock mode."""
        real_mode_status = self._get_real_mode_status()

        if real_mode_status["enabled"] and real_mode_status["ready"]:
            try:
                return self._classify_real(payload=payload)
            except Exception as exc:  # noqa: BLE001
                return self._build_mock_fallback_result(
                    payload=payload,
                    reason=(
                        "Real LLM request failed and the service fell back to mock mode: "
                        f"{exc}"
                    ),
                    context={
                        "requested_mode": "real",
                        "error_type": exc.__class__.__name__,
                        "base_url": real_mode_status["base_url"],
                        "model": real_mode_status["model"],
                        "timeout": real_mode_status["timeout"],
                    },
                )

        if real_mode_status["enabled"] and not real_mode_status["ready"]:
            missing_fields = ", ".join(real_mode_status["missing_fields"])
            return self._build_mock_fallback_result(
                payload=payload,
                reason=(
                    "Real LLM mode was enabled but the configuration is incomplete. "
                    f"Missing fields: {missing_fields}."
                ),
                context={
                    "requested_mode": "real",
                    "missing_fields": real_mode_status["missing_fields"],
                    "base_url": real_mode_status["base_url"],
                    "model": real_mode_status["model"],
                    "timeout": real_mode_status["timeout"],
                },
            )

        return self._classify_mock(payload=payload)

    def _is_real_mode_available(self) -> bool:
        """Return whether the process should attempt a real LLM call."""
        return self._get_real_mode_status()["ready"]

    def _get_real_mode_status(self) -> dict[str, Any]:
        """Return a redacted summary of real-mode readiness for fallback logging."""
        missing_fields = [
            key
            for key, value in {
                "LLM_BASE_URL": settings.llm_base_url,
                "LLM_API_KEY": settings.llm_api_key,
                "LLM_MODEL": settings.llm_model,
            }.items()
            if not value
        ]
        return {
            "enabled": settings.llm_enabled,
            "ready": settings.llm_enabled and not missing_fields,
            "missing_fields": missing_fields,
            "base_url": settings.llm_base_url,
            "model": settings.llm_model,
            "timeout": settings.llm_timeout,
        }

    def _build_mock_fallback_result(
        self,
        *,
        payload: LLMRequestPayload,
        reason: str,
        context: dict[str, Any],
    ) -> LLMResult:
        """Wrap mock inference with explicit fallback context for later inspection."""
        fallback = self._classify_mock(payload=payload)
        fallback.reasoning = f"{fallback.reasoning} {reason}".strip()
        fallback.raw_response = {
            "fallback_reason": reason,
            "fallback_context": context,
            "mock_result": fallback.raw_response,
        }
        return fallback

    def _classify_real(self, payload: LLMRequestPayload) -> LLMResult:
        """Call an OpenAI-compatible chat completions endpoint and normalize the result."""
        endpoint = self._build_chat_endpoint(settings.llm_base_url)
        request_payload = {
            "model": settings.llm_model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are assisting an email classification system. "
                        "Choose one category from the candidate list when confident. "
                        "If the evidence is weak or conflicting, choose the manual review category. "
                        "Return JSON with keys: suggested_category, confidence, reasoning."
                    ),
                },
                {
                    "role": "user",
                    "content": self._render_prompt(payload=payload),
                },
            ],
        }
        http_request = request.Request(
            endpoint,
            data=json.dumps(request_payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.llm_api_key}",
            },
            method="POST",
        )

        try:
            with request.urlopen(http_request, timeout=settings.llm_timeout) as response:
                response_text = response.read().decode("utf-8")
                raw_response = json.loads(response_text)
        except error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {error_body}") from exc
        except error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise RuntimeError(
                    f"Request timed out after {settings.llm_timeout} seconds"
                ) from exc
            raise RuntimeError(f"Network error: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"Request timed out after {settings.llm_timeout} seconds") from exc
        except socket.timeout as exc:
            raise RuntimeError(f"Request timed out after {settings.llm_timeout} seconds") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("LLM response was not valid JSON") from exc

        content = self._extract_chat_content(raw_response)
        parsed = self._parse_structured_response(content=content)
        suggested_category = parsed.get("suggested_category")
        confidence = self._normalize_confidence(parsed.get("confidence"), default=0.5)
        reasoning = str(parsed.get("reasoning") or content).strip()
        clear_decision = self._is_clear_decision(
            suggested_category=suggested_category,
            confidence=confidence,
            candidate_categories=payload.candidate_categories,
        )

        return LLMResult(
            suggested_category=suggested_category,
            confidence=confidence,
            reasoning=reasoning,
            raw_response=raw_response,
            llm_used=True,
            clear_decision=clear_decision,
            mode="real",
        )

    def _classify_mock(self, payload: LLMRequestPayload) -> LLMResult:
        """Use simple semantic keyword matching as the offline mock fallback."""
        text = " ".join(
            [
                payload.email_summary.sender,
                payload.email_summary.subject,
                payload.email_summary.body_summary,
                payload.email_summary.attachment_summary,
                " ".join(payload.matched_rule_summary),
            ]
        ).casefold()

        manual_review_name = settings.manual_review_category_name
        heuristic_scores = {
            category: 0.0
            for category in payload.candidate_categories
            if category != manual_review_name
        }
        matched_keywords: dict[str, list[str]] = {
            category: []
            for category in heuristic_scores
        }

        for category, keywords in self._keyword_map.items():
            if category not in heuristic_scores:
                continue
            for keyword in keywords:
                if keyword.casefold() in text:
                    heuristic_scores[category] += 1.0
                    matched_keywords[category].append(keyword)

        for category, score in payload.score_snapshot.items():
            if category in heuristic_scores and score > 0:
                heuristic_scores[category] += score / max(settings.rule_score_threshold * 2, 1)

        ordered_scores = sorted(
            heuristic_scores.items(),
            key=lambda item: (-item[1], item[0]),
        )
        if not ordered_scores or ordered_scores[0][1] <= 0:
            return LLMResult(
                suggested_category=manual_review_name,
                confidence=0.25,
                reasoning=(
                    "Mock LLM could not find enough semantic evidence to make a clear choice, "
                    "so the email is routed to manual review."
                ),
                raw_response={"heuristic_scores": heuristic_scores, "matched_keywords": matched_keywords},
                llm_used=False,
                clear_decision=False,
                mode="mock",
            )

        top_category, top_score = ordered_scores[0]
        second_score = ordered_scores[1][1] if len(ordered_scores) > 1 else 0.0
        score_gap = top_score - second_score

        confidence = min(0.9, round(0.42 + top_score * 0.12 + max(score_gap, 0) * 0.06, 2))
        clear_decision = self._is_clear_decision(
            suggested_category=top_category,
            confidence=confidence,
            candidate_categories=payload.candidate_categories,
        )

        if not clear_decision:
            return LLMResult(
                suggested_category=manual_review_name,
                confidence=min(confidence, 0.45),
                reasoning=(
                    "Mock LLM found partial evidence but the result is still ambiguous, "
                    "so the email is routed to manual review."
                ),
                raw_response={"heuristic_scores": heuristic_scores, "matched_keywords": matched_keywords},
                llm_used=False,
                clear_decision=False,
                mode="mock",
            )

        reasoning_keywords = ", ".join(matched_keywords[top_category][:5]) or "semantic summary"
        return LLMResult(
            suggested_category=top_category,
            confidence=confidence,
            reasoning=(
                f"Mock LLM suggests '{top_category}' based on semantic cues: {reasoning_keywords}."
            ),
            raw_response={"heuristic_scores": heuristic_scores, "matched_keywords": matched_keywords},
            llm_used=False,
            clear_decision=True,
            mode="mock",
        )

    def _build_chat_endpoint(self, base_url: str) -> str:
        """Normalize a base URL into an OpenAI-compatible chat completions endpoint."""
        normalized = base_url.rstrip("/")
        if normalized.endswith("/chat/completions"):
            return normalized
        return f"{normalized}/chat/completions"

    def _render_prompt(self, payload: LLMRequestPayload) -> str:
        """Render a compact but structured prompt for the real LLM mode."""
        return (
            "Email summary:\n"
            f"- Sender: {payload.email_summary.sender}\n"
            f"- Subject: {payload.email_summary.subject}\n"
            f"- Body: {payload.email_summary.body_summary}\n"
            f"- Attachments: {payload.email_summary.attachment_summary}\n\n"
            "Candidate categories:\n"
            f"{', '.join(payload.candidate_categories)}\n\n"
            "Matched rule summary:\n"
            f"{'; '.join(payload.matched_rule_summary) or 'No matched rules'}\n\n"
            "Score snapshot:\n"
            f"{json.dumps(payload.score_snapshot, ensure_ascii=False)}\n\n"
            "Return only JSON."
        )

    def _extract_chat_content(self, raw_response: dict[str, Any]) -> str:
        """Extract the primary content string from a chat completions response."""
        choices = raw_response.get("choices") or []
        if not choices:
            raise RuntimeError("LLM response did not contain any choices")

        message = choices[0].get("message") or {}
        content = message.get("content")

        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            text_parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text_parts.append(str(item.get("text", "")))
            return "\n".join(part for part in text_parts if part).strip()

        raise RuntimeError("LLM response content format is unsupported")

    def _parse_structured_response(self, content: str) -> dict[str, Any]:
        """Parse a JSON object from the model output, even when wrapped in fences."""
        stripped = content.strip()
        stripped = re.sub(r"^```json\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"^```\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)

        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        return {
            "suggested_category": None,
            "confidence": 0.0,
            "reasoning": stripped,
        }

    def _normalize_confidence(self, value: Any, default: float) -> float:
        """Normalize model confidence values into the range [0, 1]."""
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            return default
        return max(0.0, min(confidence, 1.0))

    def _is_clear_decision(
        self,
        suggested_category: str | None,
        confidence: float,
        candidate_categories: list[str],
    ) -> bool:
        """Return whether the LLM output is explicit enough to trust in fusion."""
        if not suggested_category:
            return False
        if suggested_category not in candidate_categories:
            return False
        if suggested_category == settings.manual_review_category_name:
            return False
        return confidence >= settings.llm_clear_confidence_threshold
