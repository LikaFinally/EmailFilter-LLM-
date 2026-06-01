from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import LogStep
from app.models.classification_log import ClassificationLog
from app.services.conflict_detector import ConflictDetectionResult
from app.services.llm_service import LLMResult
from app.services.rule_engine import RuleEvaluationResult


class LogService:
    """Helpers for writing and retrieving classification logs."""

    def create_log(
        self,
        db: Session,
        email_id: int,
        step_name: str,
        message: str,
        *,
        matched_rule_name: str | None = None,
        score_snapshot: dict[str, int] | None = None,
        details: dict | None = None,
        llm_called: bool = False,
        decision_source: str | None = None,
    ) -> ClassificationLog:
        """Persist a single log row."""
        log = ClassificationLog(
            email_id=email_id,
            step_name=step_name,
            matched_rule_name=matched_rule_name,
            score_snapshot=score_snapshot,
            details=details,
            llm_called=llm_called,
            decision_source=decision_source,
            message=message,
        )
        db.add(log)
        return log

    def write_rule_logs(
        self,
        db: Session,
        email_id: int,
        result: RuleEvaluationResult,
        *,
        llm_called: bool,
    ) -> None:
        """Write detailed logs for rule matching and score aggregation."""
        snapshot = result.score_snapshot()

        if not result.matched_rules:
            self.create_log(
                db=db,
                email_id=email_id,
                step_name="RULE_EVALUATION",
                message="No active rules matched this email.",
                score_snapshot=snapshot,
                details={
                    "matched_rule_count": 0,
                    "ordered_scores": result.ordered_scores(),
                    "top_category_name": result.top_category_name,
                    "top_score": result.top_score,
                    "second_score": result.second_score,
                },
                llm_called=llm_called,
                decision_source="RULE",
            )
            return

        for hit in result.matched_rules:
            self.create_log(
                db=db,
                email_id=email_id,
                step_name="RULE_MATCH",
                matched_rule_name=hit.rule_name,
                score_snapshot=snapshot,
                llm_called=llm_called,
                decision_source="RULE",
                message=(
                    f"Matched rule '{hit.rule_name}' on {hit.condition_type} via {hit.match_method}; "
                    f"{hit.category_name} +{hit.weight}."
                ),
                details={
                    "rule_id": hit.rule_id,
                    "rule_name": hit.rule_name,
                    "category_id": hit.category_id,
                    "category_name": hit.category_name,
                    "condition_type": hit.condition_type,
                    "match_method": hit.match_method,
                    "condition_value": hit.condition_value,
                    "weight": hit.weight,
                    "priority": hit.priority,
                },
            )

        self.create_log(
            db=db,
            email_id=email_id,
            step_name="RULE_EVALUATION",
            message=(
                f"Rule evaluation complete. Current top category: "
                f"{result.top_category_name or 'None'} ({result.top_score})."
            ),
            score_snapshot=snapshot,
            details={
                "matched_rule_count": len(result.matched_rules),
                "ordered_scores": result.ordered_scores(),
                "top_category_name": result.top_category_name,
                "top_score": result.top_score,
                "second_score": result.second_score,
            },
            llm_called=llm_called,
            decision_source="RULE",
        )

    def write_conflict_log(
        self,
        db: Session,
        email_id: int,
        result: ConflictDetectionResult,
        *,
        score_snapshot: dict[str, int],
    ) -> None:
        """Write one log row describing the conflict detector outcome."""
        if result.llm_required:
            message = "Conflict detector requested LLM assistance. " + " ".join(result.reasons)
        else:
            message = "Conflict detector judged the rule result stable enough for direct output."

        self.create_log(
            db=db,
            email_id=email_id,
            step_name=LogStep.CONFLICT_CHECK.value,
            message=message,
            score_snapshot=score_snapshot,
            details={
                "llm_required": result.llm_required,
                "reasons": result.reasons,
                "high_risk_pairs": result.high_risk_pairs,
                "no_rule_hit": result.no_rule_hit,
                "top_score_below_threshold": result.top_score_below_threshold,
                "score_gap_below_threshold": result.score_gap_below_threshold,
                "score_gap": result.score_gap,
            },
            llm_called=result.llm_required,
            decision_source="RULE",
        )

    def write_llm_log(
        self,
        db: Session,
        email_id: int,
        result: LLMResult,
        *,
        score_snapshot: dict[str, int],
    ) -> None:
        """Write one log row for the LLM branch."""
        raw_summary = ""
        if result.raw_response is not None:
            raw_summary = f" Raw response: {str(result.raw_response)[:400]}"

        self.create_log(
            db=db,
            email_id=email_id,
            step_name=LogStep.LLM_DECISION.value,
            message=(
                f"LLM mode={result.mode}, real_call={result.llm_used}, "
                f"suggested_category={result.suggested_category}, confidence={result.confidence}. "
                f"{result.reasoning}{raw_summary}"
            ),
            score_snapshot=score_snapshot,
            details={
                "suggested_category": result.suggested_category,
                "confidence": result.confidence,
                "reasoning": result.reasoning,
                "raw_response": result.raw_response,
                "llm_used": result.llm_used,
                "clear_decision": result.clear_decision,
                "mode": result.mode,
            },
            llm_called=True,
            decision_source="LLM",
        )

    def list_email_logs(self, db: Session, email_id: int) -> list[ClassificationLog]:
        """Return all logs for one email."""
        stmt = (
            select(ClassificationLog)
            .where(ClassificationLog.email_id == email_id)
            .order_by(ClassificationLog.created_at.asc(), ClassificationLog.id.asc())
        )
        return list(db.scalars(stmt))
