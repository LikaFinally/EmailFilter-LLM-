from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import ConditionType, MatchMethod
from app.models.category import Category
from app.schemas.rule import RuleDraftItem, RuleDraftMessage, RuleDraftResponse
from app.services.llm_service import LLMService


@dataclass(slots=True)
class RuleDraftGenerationResult:
    assistant_message: str
    drafts: list[RuleDraftItem]
    mode: str
    llm_used: bool
    raw_response: dict[str, Any] | str | None


class RuleDraftService:
    """Generate reviewable rule drafts from natural-language requirements."""

    _email_pattern = re.compile(r"[\w.\-+%]+@[\w.\-]+\.[A-Za-z]{2,}")
    _domain_pattern = re.compile(r"(?:[\w-]+\.)+[A-Za-z]{2,}")
    _quoted_pattern = re.compile(r'["“”‘’「」『』](.+?)["“”‘’「」『』]')
    _draft_container_keys = (
        "drafts",
        "rules",
        "items",
        "suggestions",
        "rule_drafts",
        "results",
        "data",
        "result",
        "draft",
    )
    _category_keys = (
        "target_category",
        "category",
        "category_name",
        "target",
        "分类",
        "目标分类",
    )
    _condition_type_keys = (
        "condition_type",
        "conditionType",
        "field",
        "target_field",
        "匹配字段",
        "字段",
    )
    _match_method_keys = (
        "match_method",
        "matchMethod",
        "match_type",
        "method",
        "匹配方式",
        "匹配方法",
    )
    _condition_value_keys = (
        "condition_value",
        "conditionValue",
        "value",
        "pattern",
        "keyword",
        "keywords",
        "text",
        "条件值",
        "规则值",
        "关键词",
        "关键字",
    )
    _weight_keys = ("weight", "score", "权重")
    _priority_keys = ("priority", "order", "优先级")
    _notes_keys = ("notes", "note", "reasoning", "description", "说明", "备注")

    def __init__(self) -> None:
        self.llm_service = LLMService()

    def generate_drafts(
        self,
        db: Session,
        *,
        messages: list[RuleDraftMessage],
        max_drafts: int,
    ) -> RuleDraftResponse:
        """Generate normalized rule drafts using real LLM or mock fallback."""
        categories = self._list_active_categories(db=db)
        category_map = {category.name: category for category in categories}

        if not category_map:
            return RuleDraftResponse(
                assistant_message="当前没有可用分类，无法生成规则草稿。",
                drafts=[],
                mode="mock",
                llm_used=False,
                raw_response=None,
            )

        real_mode_status = self.llm_service._get_real_mode_status()
        if real_mode_status["enabled"] and real_mode_status["ready"]:
            try:
                result = self._generate_real(
                    messages=messages,
                    category_map=category_map,
                    max_drafts=max_drafts,
                )
                if result.drafts:
                    return RuleDraftResponse(
                        assistant_message=result.assistant_message,
                        drafts=result.drafts,
                        mode=result.mode,
                        llm_used=result.llm_used,
                        raw_response=result.raw_response,
                    )
                return self._build_mock_fallback_response(
                    messages=messages,
                    category_map=category_map,
                    max_drafts=max_drafts,
                    assistant_message=(
                        f"{result.assistant_message} 真实 LLM 已返回内容，但未生成可回填的结构化草稿，"
                        "系统已自动回退到 Mock 草稿。"
                    ),
                    raw_response={
                        "fallback_reason": "empty_or_unusable_real_drafts",
                        "real_result": {
                            "assistant_message": result.assistant_message,
                            "raw_response": result.raw_response,
                        },
                    },
                )
            except Exception as exc:  # noqa: BLE001
                return self._build_mock_fallback_response(
                    messages=messages,
                    category_map=category_map,
                    max_drafts=max_drafts,
                    assistant_message=f"真实 LLM 调用失败，已自动回退到 Mock 草稿：{exc}",
                    raw_response={
                        "fallback_reason": str(exc),
                        "fallback_context": {
                            "requested_mode": "real",
                            "base_url": real_mode_status["base_url"],
                            "model": real_mode_status["model"],
                            "timeout": real_mode_status["timeout"],
                        },
                    },
                )

        if real_mode_status["enabled"] and not real_mode_status["ready"]:
            missing_fields = ", ".join(real_mode_status["missing_fields"])
            return self._build_mock_fallback_response(
                messages=messages,
                category_map=category_map,
                max_drafts=max_drafts,
                assistant_message=(
                    "真实 LLM 配置不完整，"
                    f"缺少：{missing_fields}，已自动回退到 Mock 草稿。"
                ),
                raw_response={
                    "fallback_reason": "incomplete_real_llm_configuration",
                    "fallback_context": {
                        "requested_mode": "real",
                        "missing_fields": real_mode_status["missing_fields"],
                    },
                },
            )

        fallback = self._generate_mock(
            messages=messages,
            category_map=category_map,
            max_drafts=max_drafts,
        )
        return RuleDraftResponse(
            assistant_message=fallback.assistant_message,
            drafts=fallback.drafts,
            mode=fallback.mode,
            llm_used=fallback.llm_used,
            raw_response=fallback.raw_response,
        )

    def _generate_real(
        self,
        *,
        messages: list[RuleDraftMessage],
        category_map: dict[str, Category],
        max_drafts: int,
    ) -> RuleDraftGenerationResult:
        """Generate drafts through the configured real LLM endpoint."""
        endpoint = self.llm_service._build_chat_endpoint(settings.llm_base_url)
        category_names = list(category_map.keys())
        request_payload = {
            "model": settings.llm_model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You generate email rule drafts for an email classification system. "
                        "Only use categories from the provided category list. "
                        "Only use condition_type values: sender, subject, body, attachment. "
                        "Only use match_method values: contains, exact, regex, domain. "
                        "Return only JSON with keys assistant_message and drafts. "
                        "Each draft must contain target_category, condition_type, match_method, "
                        "condition_value, weight, priority, notes."
                    ),
                },
                {
                    "role": "user",
                    "content": self._render_real_prompt(
                        messages=messages,
                        category_names=category_names,
                        max_drafts=max_drafts,
                    ),
                },
            ],
        }
        req = urllib_request.Request(
            endpoint,
            data=json.dumps(request_payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.llm_api_key}",
            },
            method="POST",
        )

        try:
            with urllib_request.urlopen(req, timeout=settings.llm_timeout) as response:
                raw_response = json.loads(response.read().decode("utf-8"))
        except urllib_error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {error_body}") from exc
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(str(exc)) from exc

        content = self.llm_service._extract_chat_content(raw_response)
        parsed = self.llm_service._parse_structured_response(content)
        assistant_message = str(
            parsed.get("assistant_message")
            or parsed.get("message")
            or parsed.get("summary")
            or "已生成规则草稿，请审核后再保存。"
        ).strip()
        drafts = self._normalize_drafts(
            raw_drafts=self._extract_raw_drafts(parsed),
            category_map=category_map,
            max_drafts=max_drafts,
        )
        return RuleDraftGenerationResult(
            assistant_message=assistant_message,
            drafts=drafts,
            mode="real",
            llm_used=True,
            raw_response=raw_response,
        )

    def _generate_mock(
        self,
        *,
        messages: list[RuleDraftMessage],
        category_map: dict[str, Category],
        max_drafts: int,
    ) -> RuleDraftGenerationResult:
        """Generate predictable drafts from local heuristics for offline demos."""
        combined_text = "\n".join(message.content for message in messages).strip()
        lowered = combined_text.casefold()
        category_name = self._detect_category(lowered=lowered, category_map=category_map)
        category = category_map.get(category_name) if category_name else None

        drafts: list[RuleDraftItem] = []
        seen_keys: set[tuple[str, str, str, str]] = set()

        for email in self._email_pattern.findall(combined_text):
            self._append_unique_draft(
                drafts,
                seen_keys,
                self._build_draft(
                    category=category,
                    target_category=category_name,
                    condition_type=ConditionType.SENDER,
                    match_method=MatchMethod.EXACT,
                    condition_value=email,
                    weight=8,
                    priority=20,
                    notes="根据自然语言描述提取到明确发件人地址。",
                ),
            )

        for domain in self._extract_domains(combined_text):
            self._append_unique_draft(
                drafts,
                seen_keys,
                self._build_draft(
                    category=category,
                    target_category=category_name,
                    condition_type=ConditionType.SENDER,
                    match_method=MatchMethod.DOMAIN,
                    condition_value=domain,
                    weight=7,
                    priority=30,
                    notes="根据自然语言描述提取到发件人域名。",
                ),
            )

        for phrase in self._extract_key_phrases(combined_text):
            self._append_unique_draft(
                drafts,
                seen_keys,
                self._build_draft(
                    category=category,
                    target_category=category_name,
                    condition_type=self._detect_condition_type(lowered=lowered, phrase=phrase),
                    match_method=self._detect_match_method(lowered=lowered),
                    condition_value=phrase,
                    weight=6,
                    priority=40,
                    notes="根据描述中的关键词短语生成。",
                ),
            )

        if not drafts:
            generic_value = self._extract_generic_keyword(combined_text)
            self._append_unique_draft(
                drafts,
                seen_keys,
                self._build_draft(
                    category=category,
                    target_category=category_name,
                    condition_type=self._detect_condition_type(lowered=lowered, phrase=generic_value),
                    match_method=self._detect_match_method(lowered=lowered),
                    condition_value=generic_value,
                    weight=5,
                    priority=50,
                    notes="Mock 模式未识别出更明确模式，因此生成了一条通用草稿。",
                ),
            )

        final_drafts = drafts[:max_drafts]
        category_text = category_name or "未明确分类"
        return RuleDraftGenerationResult(
            assistant_message=(
                f"已根据你的描述生成 {len(final_drafts)} 条规则草稿，目标分类倾向于“{category_text}”。 "
                "请逐条审核后再回填到新增规则表单。"
            ),
            drafts=final_drafts,
            mode="mock",
            llm_used=False,
            raw_response={
                "messages": [message.model_dump() for message in messages],
                "draft_count": len(final_drafts),
            },
        )

    def _build_mock_fallback_response(
        self,
        *,
        messages: list[RuleDraftMessage],
        category_map: dict[str, Category],
        max_drafts: int,
        assistant_message: str,
        raw_response: dict[str, Any],
    ) -> RuleDraftResponse:
        """Return mock drafts while preserving the reason for the fallback."""
        fallback = self._generate_mock(
            messages=messages,
            category_map=category_map,
            max_drafts=max_drafts,
        )
        fallback.assistant_message = f"{fallback.assistant_message} {assistant_message}".strip()
        fallback.raw_response = {
            **raw_response,
            "mock_result": fallback.raw_response,
        }
        return RuleDraftResponse(
            assistant_message=fallback.assistant_message,
            drafts=fallback.drafts,
            mode=fallback.mode,
            llm_used=fallback.llm_used,
            raw_response=fallback.raw_response,
        )

    def _list_active_categories(self, db: Session) -> list[Category]:
        stmt = select(Category).where(Category.is_active.is_(True)).order_by(Category.id.asc())
        return list(db.scalars(stmt))

    def _render_real_prompt(
        self,
        *,
        messages: list[RuleDraftMessage],
        category_names: list[str],
        max_drafts: int,
    ) -> str:
        conversation = "\n".join(
            f"{message.role}: {message.content}"
            for message in messages
        )
        return (
            "Category list:\n"
            f"{', '.join(category_names)}\n\n"
            "Conversation:\n"
            f"{conversation}\n\n"
            f"Generate at most {max_drafts} rule drafts. "
            "The drafts must be suitable for manual review before saving."
        )

    def _extract_raw_drafts(self, parsed: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract draft items from common model response layouts."""
        for key in self._draft_container_keys:
            value = parsed.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                nested = self._extract_raw_drafts(value)
                if nested:
                    return nested
                if self._looks_like_draft_item(value):
                    return [value]

        if self._looks_like_draft_item(parsed):
            return [parsed]
        return []

    def _looks_like_draft_item(self, value: dict[str, Any]) -> bool:
        return any(key in value for key in self._condition_value_keys) and (
            any(key in value for key in self._condition_type_keys)
            or any(key in value for key in self._match_method_keys)
        )

    def _normalize_drafts(
        self,
        *,
        raw_drafts: Any,
        category_map: dict[str, Category],
        max_drafts: int,
    ) -> list[RuleDraftItem]:
        drafts: list[RuleDraftItem] = []
        if isinstance(raw_drafts, dict):
            draft_items = [raw_drafts]
        elif isinstance(raw_drafts, list):
            draft_items = [item for item in raw_drafts if isinstance(item, dict)]
        else:
            return drafts

        for item in draft_items:
            category = self._resolve_category(item=item, category_map=category_map)
            if category is None:
                continue

            condition_type = self._normalize_condition_type(
                self._first_value(item, self._condition_type_keys)
            )
            match_method = self._normalize_match_method(
                self._first_value(item, self._match_method_keys)
            )
            condition_value = self._normalize_condition_value(
                self._first_value(item, self._condition_value_keys)
            )
            if condition_type is None or match_method is None or not condition_value:
                continue

            drafts.append(
                RuleDraftItem(
                    target_category=category.name,
                    category_id=category.id,
                    condition_type=condition_type,
                    match_method=match_method,
                    condition_value=condition_value[:255],
                    weight=self._clamp_int(
                        self._first_value(item, self._weight_keys),
                        minimum=1,
                        maximum=20,
                        default=5,
                    ),
                    priority=self._clamp_int(
                        self._first_value(item, self._priority_keys),
                        minimum=0,
                        maximum=9999,
                        default=100,
                    ),
                    notes=self._normalize_optional_text(self._first_value(item, self._notes_keys)),
                )
            )
            if len(drafts) >= max_drafts:
                break

        return drafts

    def _resolve_category(
        self,
        *,
        item: dict[str, Any],
        category_map: dict[str, Category],
    ) -> Category | None:
        raw_category = self._first_value(item, self._category_keys)
        category_id = item.get("category_id")

        if raw_category is not None:
            raw_text = str(raw_category).strip()
            if raw_text in category_map:
                return category_map[raw_text]

            normalized_text = self._normalize_text_token(raw_text)
            for category_name, category in category_map.items():
                normalized_name = self._normalize_text_token(category_name)
                if (
                    normalized_text == normalized_name
                    or normalized_name in normalized_text
                    or normalized_text in normalized_name
                ):
                    return category

        if category_id is not None:
            try:
                category_id_int = int(category_id)
            except (TypeError, ValueError):
                return None
            for category in category_map.values():
                if category.id == category_id_int:
                    return category
        return None

    def _detect_category(self, *, lowered: str, category_map: dict[str, Category]) -> str | None:
        for category_name in category_map:
            if category_name.casefold() in lowered:
                return category_name

        for category_name, keywords in LLMService._keyword_map.items():
            if category_name not in category_map:
                continue
            if any(keyword.casefold() in lowered for keyword in keywords):
                return category_name
        return next(iter(category_map), None)

    def _extract_domains(self, text: str) -> list[str]:
        domains: list[str] = []
        for domain in self._domain_pattern.findall(text):
            normalized = domain.lower()
            if "@" in normalized:
                normalized = normalized.split("@", 1)[1]
            if normalized.startswith("www."):
                normalized = normalized[4:]
            if normalized not in domains:
                domains.append(normalized)
        return domains

    def _extract_key_phrases(self, text: str) -> list[str]:
        phrases = [phrase.strip() for phrase in self._quoted_pattern.findall(text)]
        cleaned: list[str] = []
        for phrase in phrases:
            if phrase and phrase not in cleaned:
                cleaned.append(phrase[:255])
        return cleaned[:3]

    def _extract_generic_keyword(self, text: str) -> str:
        stripped = re.sub(r"\s+", " ", text).strip()
        if not stripped:
            return "待补充关键词"
        return stripped[:30]

    def _detect_condition_type(self, *, lowered: str, phrase: str) -> ConditionType:
        if "附件" in lowered or "attachment" in lowered:
            return ConditionType.ATTACHMENT
        if "正文" in lowered or "body" in lowered:
            return ConditionType.BODY
        if "发件人" in lowered or "sender" in lowered or "域名" in lowered:
            return ConditionType.SENDER
        if phrase.lower().endswith((".pdf", ".doc", ".docx", ".xlsx")):
            return ConditionType.ATTACHMENT
        return ConditionType.SUBJECT

    def _detect_match_method(self, *, lowered: str) -> MatchMethod:
        if "正则" in lowered or "regex" in lowered:
            return MatchMethod.REGEX
        if "精确" in lowered or "exact" in lowered:
            return MatchMethod.EXACT
        if "域名" in lowered or "domain" in lowered:
            return MatchMethod.DOMAIN
        return MatchMethod.CONTAINS

    def _build_draft(
        self,
        *,
        category: Category | None,
        target_category: str | None,
        condition_type: ConditionType,
        match_method: MatchMethod,
        condition_value: str,
        weight: int,
        priority: int,
        notes: str,
    ) -> RuleDraftItem:
        return RuleDraftItem(
            target_category=target_category or (category.name if category else settings.manual_review_category_name),
            category_id=category.id if category else None,
            condition_type=condition_type,
            match_method=match_method,
            condition_value=condition_value[:255],
            weight=weight,
            priority=priority,
            notes=notes,
        )

    def _append_unique_draft(
        self,
        drafts: list[RuleDraftItem],
        seen_keys: set[tuple[str, str, str, str]],
        draft: RuleDraftItem,
    ) -> None:
        key = (
            draft.target_category,
            draft.condition_type.value,
            draft.match_method.value,
            draft.condition_value,
        )
        if key in seen_keys:
            return
        seen_keys.add(key)
        drafts.append(draft)

    def _normalize_condition_type(self, value: Any) -> ConditionType | None:
        if isinstance(value, ConditionType):
            return value

        token = self._normalize_text_token(value)
        alias_map = {
            ConditionType.SENDER: {
                "sender",
                "from",
                "发件人",
                "发件地址",
                "发件邮箱",
                "发送者",
                "邮件发件人",
                "发件域名",
            },
            ConditionType.SUBJECT: {
                "subject",
                "title",
                "主题",
                "邮件主题",
                "标题",
                "subjectline",
            },
            ConditionType.BODY: {
                "body",
                "content",
                "text",
                "正文",
                "邮件正文",
                "内容",
                "邮件内容",
            },
            ConditionType.ATTACHMENT: {
                "attachment",
                "attachments",
                "file",
                "filename",
                "附件",
                "附件名",
                "附件文件",
                "文件名",
            },
        }
        for condition_type, aliases in alias_map.items():
            if token in {self._normalize_text_token(alias) for alias in aliases}:
                return condition_type
        return None

    def _normalize_match_method(self, value: Any) -> MatchMethod | None:
        if isinstance(value, MatchMethod):
            return value

        token = self._normalize_text_token(value)
        alias_map = {
            MatchMethod.CONTAINS: {
                "contains",
                "contain",
                "includes",
                "substring",
                "包含",
                "含有",
                "包含关键词",
                "关键字包含",
            },
            MatchMethod.EXACT: {
                "exact",
                "equals",
                "equal",
                "fullmatch",
                "精确",
                "精准",
                "精确匹配",
                "完全匹配",
            },
            MatchMethod.REGEX: {
                "regex",
                "regexp",
                "pattern",
                "正则",
                "正则表达式",
                "正则匹配",
            },
            MatchMethod.DOMAIN: {
                "domain",
                "emaildomain",
                "域名",
                "域名匹配",
                "邮箱域名",
                "发件域名",
            },
        }
        for match_method, aliases in alias_map.items():
            if token in {self._normalize_text_token(alias) for alias in aliases}:
                return match_method
        return None

    def _normalize_condition_value(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (list, tuple, set)):
            for item in value:
                normalized = self._normalize_condition_value(item)
                if normalized:
                    return normalized
            return ""
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False)
        return str(value).strip()

    def _normalize_optional_text(self, value: Any) -> str | None:
        normalized = self._normalize_condition_value(value)
        return normalized or None

    def _normalize_text_token(self, value: Any) -> str:
        if value is None:
            return ""
        text = str(value).casefold().strip()
        return re.sub(r'[\s_\-:：，,。.；;（）()\[\]【】"“”\'‘’]+', "", text)

    def _first_value(self, payload: dict[str, Any], keys: tuple[str, ...]) -> Any:
        for key in keys:
            if key in payload and payload[key] is not None:
                return payload[key]
        return None

    def _clamp_int(self, value: Any, *, minimum: int, maximum: int, default: int) -> int:
        try:
            normalized = int(value)
        except (TypeError, ValueError):
            return default
        return max(minimum, min(normalized, maximum))
