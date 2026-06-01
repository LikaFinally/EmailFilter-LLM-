from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.services.rule_engine import RuleEvaluationResult


@dataclass(slots=True)
class ConflictDetectionResult:
    llm_required: bool
    reasons: list[str]
    high_risk_pairs: list[tuple[str, str]]
    no_rule_hit: bool
    top_score_below_threshold: bool
    score_gap_below_threshold: bool
    score_gap: int

    @property
    def is_stable(self) -> bool:
        """Return whether the rule result can be used directly."""
        return not self.llm_required


class ConflictDetector:
    """Decide whether a rule result is stable enough to trust directly."""

    def detect(self, result: RuleEvaluationResult) -> ConflictDetectionResult:
        """Evaluate rule output and determine if the LLM branch should run."""
        reasons: list[str] = []
        high_risk_pairs = self._find_high_risk_pairs(result=result)
        no_rule_hit = not result.matched_rules
        top_score_below_threshold = False
        score_gap_below_threshold = False
        score_gap = max(result.top_score - result.second_score, 0)

        if no_rule_hit:
            reasons.append("No rules matched this email.")
        else:
            if result.top_score < settings.rule_score_threshold:
                top_score_below_threshold = True
                reasons.append(
                    f"Top score {result.top_score} is below threshold {settings.rule_score_threshold}."
                )

            if score_gap < settings.rule_score_diff_threshold:
                score_gap_below_threshold = True
                reasons.append(
                    "The score gap between the top two categories is below the configured threshold."
                )

        if high_risk_pairs:
            pair_text = ", ".join(f"{left} <-> {right}" for left, right in high_risk_pairs)
            reasons.append(f"Mutually exclusive high-risk categories were both matched: {pair_text}.")

        return ConflictDetectionResult(
            llm_required=bool(reasons),
            reasons=reasons,
            high_risk_pairs=high_risk_pairs,
            no_rule_hit=no_rule_hit,
            top_score_below_threshold=top_score_below_threshold,
            score_gap_below_threshold=score_gap_below_threshold,
            score_gap=score_gap,
        )

    def _find_high_risk_pairs(self, result: RuleEvaluationResult) -> list[tuple[str, str]]:
        """Return configured category pairs that were both matched by rules."""
        matched_categories = result.matched_category_names()
        conflicts: list[tuple[str, str]] = []
        for left, right in settings.high_risk_conflict_pairs:
            if left in matched_categories and right in matched_categories:
                conflicts.append((left, right))
        return conflicts
