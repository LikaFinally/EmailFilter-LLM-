from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.constants import ConditionType, MatchMethod
from app.models.category import Category
from app.models.email import Email
from app.models.rule import Rule


@dataclass(slots=True)
class RuleHit:
    rule_id: int
    rule_name: str
    category_id: int
    category_name: str
    condition_type: str
    match_method: str
    condition_value: str
    weight: int
    priority: int


@dataclass(slots=True)
class RuleEvaluationResult:
    matched_rules: list[RuleHit]
    category_scores: dict[int, int]
    category_names: dict[int, str]
    top_category_id: int | None
    top_category_name: str | None
    top_score: int
    second_score: int

    def score_snapshot(self) -> dict[str, int]:
        """Return score details keyed by category name for logging."""
        return {
            self.category_names[category_id]: score
            for category_id, score in self.category_scores.items()
        }

    def matched_category_names(self) -> set[str]:
        """Return category names that have positive rule scores."""
        return {
            self.category_names[category_id]
            for category_id, score in self.category_scores.items()
            if score > 0
        }

    def ordered_scores(self) -> list[tuple[str, int]]:
        """Return non-zero category scores in descending order."""
        return sorted(
            (
                (self.category_names[category_id], score)
                for category_id, score in self.category_scores.items()
                if score > 0
            ),
            key=lambda item: (-item[1], item[0]),
        )


class RuleEngine:
    """Evaluate enabled rules for a single email."""

    def __init__(self, db: Session):
        self.db = db

    def evaluate_email(self, email: Email) -> RuleEvaluationResult:
        """Run all active rules against one email and aggregate scores."""
        categories = list(
            self.db.scalars(
                select(Category).where(Category.is_active.is_(True)).order_by(Category.id.asc())
            )
        )
        category_names = {category.id: category.name for category in categories}
        category_scores = {category.id: 0 for category in categories}

        stmt = (
            select(Rule)
            .join(Rule.category)
            .options(selectinload(Rule.category))
            .where(Rule.is_active.is_(True), Category.is_active.is_(True))
            .order_by(Rule.priority.asc(), Rule.id.asc())
        )
        rules = list(self.db.scalars(stmt))

        matched_rules: list[RuleHit] = []
        for rule in rules:
            if self._rule_matches(email=email, rule=rule):
                category_scores[rule.category_id] = category_scores.get(rule.category_id, 0) + rule.weight
                matched_rules.append(
                    RuleHit(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        category_id=rule.category_id,
                        category_name=rule.category.name,
                        condition_type=rule.condition_type,
                        match_method=rule.match_method,
                        condition_value=rule.condition_value,
                        weight=rule.weight,
                        priority=rule.priority,
                    )
                )

        positive_scores = sorted(
            (
                (category_id, score)
                for category_id, score in category_scores.items()
                if score > 0
            ),
            key=lambda item: (-item[1], category_names[item[0]], item[0]),
        )

        if positive_scores:
            top_category_id, top_score = positive_scores[0]
            second_score = positive_scores[1][1] if len(positive_scores) > 1 else 0
            top_category_name = category_names[top_category_id]
        else:
            top_category_id = None
            top_category_name = None
            top_score = 0
            second_score = 0

        return RuleEvaluationResult(
            matched_rules=matched_rules,
            category_scores=category_scores,
            category_names=category_names,
            top_category_id=top_category_id,
            top_category_name=top_category_name,
            top_score=top_score,
            second_score=second_score,
        )

    def _rule_matches(self, email: Email, rule: Rule) -> bool:
        """Check whether a single rule matches the selected email field."""
        field_values = self._get_field_values(email=email, condition_type=rule.condition_type)
        return any(
            self._match_value(
                candidate=value,
                expected=rule.condition_value,
                match_method=rule.match_method,
            )
            for value in field_values
        )

    def _get_field_values(self, email: Email, condition_type: str) -> list[str]:
        """Return the email field values used for rule matching."""
        if condition_type == ConditionType.SENDER.value:
            return [email.sender]
        if condition_type == ConditionType.SUBJECT.value:
            return [email.subject]
        if condition_type == ConditionType.BODY.value:
            return [email.body]
        if condition_type == ConditionType.ATTACHMENT.value:
            return list(email.attachments or [])
        return []

    def _match_value(self, candidate: str, expected: str, match_method: str) -> bool:
        """Dispatch rule matching by strategy."""
        if match_method == MatchMethod.CONTAINS.value:
            return expected.casefold() in candidate.casefold()
        if match_method == MatchMethod.EXACT.value:
            return candidate.casefold().strip() == expected.casefold().strip()
        if match_method == MatchMethod.REGEX.value:
            return self._regex_matches(candidate=candidate, pattern=expected)
        if match_method == MatchMethod.DOMAIN.value:
            return self._domain_matches(candidate=candidate, expected=expected)
        return False

    def _regex_matches(self, candidate: str, pattern: str) -> bool:
        """Safely evaluate a regex rule."""
        try:
            return re.search(pattern, candidate, flags=re.IGNORECASE) is not None
        except re.error:
            return False

    def _domain_matches(self, candidate: str, expected: str) -> bool:
        """Match a sender domain or domain-like token."""
        expected_domain = expected.casefold().strip()
        candidate_text = candidate.casefold().strip()

        if "@" in candidate_text:
            domain = candidate_text.rsplit("@", maxsplit=1)[1]
            return domain == expected_domain or domain.endswith(f".{expected_domain}")

        domains = re.findall(
            r"[a-z0-9._%+-]+@([a-z0-9.-]+\.[a-z]{2,})",
            candidate_text,
        )
        if domains:
            return any(
                domain == expected_domain or domain.endswith(f".{expected_domain}")
                for domain in domains
            )

        return candidate_text == expected_domain or candidate_text.endswith(f".{expected_domain}")
