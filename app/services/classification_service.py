from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.exc import OperationalError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import ClassificationSource, LogStep, ProcessStatus
from app.core.database import SessionLocal, rebuild_sqlite_engine
from app.models.category import Category
from app.models.classification import Classification
from app.models.classification_log import ClassificationLog
from app.models.email import Email
from app.models.manual_correction import ManualCorrection
from app.schemas.classification import ClassificationCorrectionCreate
from app.services import email_service
from app.services.conflict_detector import ConflictDetectionResult, ConflictDetector
from app.services.llm_service import ClassificationDecision, LLMResult, LLMService
from app.services.log_service import LogService
from app.services.rule_engine import RuleEngine, RuleEvaluationResult


class EmailNotFoundError(ValueError):
    """Raised when an email id does not exist."""


class ClassificationNotFoundError(ValueError):
    """Raised when a classification id does not exist."""


class CategoryNotFoundError(ValueError):
    """Raised when a category id or name does not exist."""


@dataclass(slots=True)
class BatchClassificationOutcome:
    email_id: int
    classification_id: int | None
    category_name: str | None
    source: str | None
    process_status: str
    error: str | None = None


class ClassificationService:
    """Coordinate rules, conflict detection, LLM assistance and persistence."""

    def __init__(self) -> None:
        self.log_service = LogService()
        self.llm_service = LLMService()
        self.conflict_detector = ConflictDetector()

    def classify_email(self, db: Session, email_id: int) -> Classification:
        """Classify one email and persist the full decision trail."""
        email = self._get_email(db=db, email_id=email_id)
        category_map = self._get_active_category_map(db=db)
        manual_review_category = self._get_manual_review_category(category_map=category_map)

        rule_result = RuleEngine(db).evaluate_email(email=email)
        conflict_result = self.conflict_detector.detect(result=rule_result)
        score_snapshot = rule_result.score_snapshot()

        llm_result: LLMResult | None = None
        if conflict_result.llm_required:
            llm_payload = self.llm_service.build_request_payload(
                email=email,
                candidate_categories=list(category_map.keys()),
                rule_result=rule_result,
            )
            # Real LLM calls can take seconds. End the current SQLite read transaction
            # before waiting so other UI actions, such as rule toggles, are not blocked.
            db.rollback()
            llm_result = self.llm_service.classify(payload=llm_payload)
            email = self._get_email(db=db, email_id=email_id)
            category_map = self._get_active_category_map(db=db)
            manual_review_category = self._get_manual_review_category(category_map=category_map)

        decision = self._fuse_decision(
            category_map=category_map,
            manual_review_category=manual_review_category,
            rule_result=rule_result,
            conflict_result=conflict_result,
            llm_result=llm_result,
        )

        return self._persist_classification_result_with_retries(
            db=db,
            email=email,
            email_id=email_id,
            rule_result=rule_result,
            conflict_result=conflict_result,
            score_snapshot=score_snapshot,
            llm_result=llm_result,
            decision=decision,
            manual_review_category_id=manual_review_category.id,
        )

    def _persist_classification_result_with_retries(
        self,
        *,
        db: Session,
        email: Email,
        email_id: int,
        rule_result: RuleEvaluationResult,
        conflict_result: ConflictDetectionResult,
        score_snapshot: dict[str, int],
        llm_result: LLMResult | None,
        decision: ClassificationDecision,
        manual_review_category_id: int,
    ) -> Classification:
        """Persist a completed decision, refreshing SQLite connections if needed."""
        try:
            return self._persist_classification_result(
                db=db,
                email=email,
                rule_result=rule_result,
                conflict_result=conflict_result,
                score_snapshot=score_snapshot,
                llm_result=llm_result,
                decision=decision,
                manual_review_category_id=manual_review_category_id,
            )
        except OperationalError:
            db.rollback()
            rebuild_sqlite_engine()

        last_error: OperationalError | None = None
        for _ in range(3):
            retry_db = SessionLocal()
            try:
                retry_email = self._get_email(db=retry_db, email_id=email_id)
                return self._persist_classification_result(
                    db=retry_db,
                    email=retry_email,
                    rule_result=rule_result,
                    conflict_result=conflict_result,
                    score_snapshot=score_snapshot,
                    llm_result=llm_result,
                    decision=decision,
                    manual_review_category_id=manual_review_category_id,
                )
            except OperationalError as exc:
                last_error = exc
                retry_db.rollback()
                rebuild_sqlite_engine()
            finally:
                retry_db.close()

        if last_error is not None:
            raise last_error
        raise RuntimeError("Classification persistence failed without a captured database error")

    def _persist_classification_result(
        self,
        *,
        db: Session,
        email: Email,
        rule_result: RuleEvaluationResult,
        conflict_result: ConflictDetectionResult,
        score_snapshot: dict[str, int],
        llm_result: LLMResult | None,
        decision: ClassificationDecision,
        manual_review_category_id: int,
    ) -> Classification:
        """Persist logs and final classification for a completed decision."""
        self.log_service.write_rule_logs(
            db=db,
            email_id=email.id,
            result=rule_result,
            llm_called=conflict_result.llm_required,
        )
        self.log_service.write_conflict_log(
            db=db,
            email_id=email.id,
            result=conflict_result,
            score_snapshot=score_snapshot,
        )
        if llm_result is not None:
            self.log_service.write_llm_log(
                db=db,
                email_id=email.id,
                result=llm_result,
                score_snapshot=score_snapshot,
            )

        classification = self._upsert_classification(db=db, email=email, decision=decision)
        email.process_status = (
            ProcessStatus.REVIEW_REQUIRED.value
            if decision.category_id == manual_review_category_id
            else ProcessStatus.CLASSIFIED.value
        )

        self.log_service.create_log(
            db=db,
            email_id=email.id,
            step_name=LogStep.FINAL_DECISION.value,
            message=(
                f"Final category: {decision.category_name}. "
                f"Decision source: {decision.source}. {decision.reasoning}"
            ),
            score_snapshot=score_snapshot,
            details={
                "category_id": decision.category_id,
                "category_name": decision.category_name,
                "confidence": decision.confidence,
                "source": decision.source,
                "reasoning": decision.reasoning,
            },
            llm_called=conflict_result.llm_required,
            decision_source=decision.source,
        )

        db.commit()
        db.refresh(classification)
        return self.get_classification(db=db, classification_id=classification.id)

    def classify_pending_emails(
        self,
        db: Session,
        statuses: list[str] | None = None,
        limit: int | None = None,
    ) -> list[BatchClassificationOutcome]:
        """Classify all emails in pending states and continue past individual failures."""
        target_statuses = statuses or list(settings.pending_classification_statuses)
        emails = email_service.list_emails_by_status(
            db=db,
            statuses=target_statuses,
            limit=limit,
        )

        outcomes: list[BatchClassificationOutcome] = []
        for email in emails:
            try:
                classification = self.classify_email(db=db, email_id=email.id)
                outcomes.append(
                    BatchClassificationOutcome(
                        email_id=email.id,
                        classification_id=classification.id,
                        category_name=classification.category_name,
                        source=classification.source,
                        process_status=classification.email.process_status if classification.email else "",
                    )
                )
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                current_email = email_service.get_email(db=db, email_id=email.id)
                outcomes.append(
                    BatchClassificationOutcome(
                        email_id=email.id,
                        classification_id=None,
                        category_name=None,
                        source=None,
                        process_status=(
                            current_email.process_status
                            if current_email is not None
                            else ProcessStatus.IMPORTED.value
                        ),
                        error=str(exc),
                    )
                )

        return outcomes

    def list_classifications(
        self,
        db: Session,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Classification]:
        """Return persisted classification records."""
        stmt = (
            select(Classification)
            .options(selectinload(Classification.category), selectinload(Classification.email))
            .order_by(Classification.id.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(db.scalars(stmt))

    def get_classification(self, db: Session, classification_id: int) -> Classification:
        """Return one classification with category and email relationships loaded."""
        stmt = (
            select(Classification)
            .options(selectinload(Classification.category), selectinload(Classification.email))
            .where(Classification.id == classification_id)
        )
        classification = db.scalar(stmt)
        if classification is None:
            raise ClassificationNotFoundError(f"Classification {classification_id} does not exist")
        return classification

    def correct_classification(
        self,
        db: Session,
        classification_id: int,
        payload: ClassificationCorrectionCreate,
    ) -> Classification:
        """Apply a manual correction and update the current classification result."""
        classification = self._get_classification_with_email(db=db, classification_id=classification_id)
        corrected_category = self._get_category_by_id(
            db=db,
            category_id=payload.corrected_category_id,
        )

        original_category_id = classification.category_id
        original_category_name = classification.category_name or str(original_category_id)
        correction = ManualCorrection(
            email_id=classification.email_id,
            original_category_id=original_category_id,
            corrected_category_id=corrected_category.id,
            reasoning=payload.reasoning,
        )
        db.add(correction)

        classification.category_id = corrected_category.id
        classification.category = corrected_category
        classification.confidence = 1.0
        classification.source = ClassificationSource.MANUAL.value
        classification.reasoning = payload.reasoning or (
            f"Manually corrected to '{corrected_category.name}'."
        )
        classification.email.process_status = ProcessStatus.CLASSIFIED.value

        self.log_service.create_log(
            db=db,
            email_id=classification.email_id,
            step_name=LogStep.MANUAL_CORRECTION.value,
            message=(
                f"Manual correction applied: {original_category_name} -> {corrected_category.name}. "
                f"{payload.reasoning or ''}".strip()
            ),
            details={
                "original_category_id": original_category_id,
                "original_category_name": original_category_name,
                "corrected_category_id": corrected_category.id,
                "corrected_category_name": corrected_category.name,
                "reasoning": payload.reasoning,
            },
            llm_called=False,
            decision_source=ClassificationSource.MANUAL.value,
        )

        db.commit()
        db.refresh(classification)
        return self.get_classification(db=db, classification_id=classification.id)

    def export_email_trace(self, db: Session, email_id: int) -> dict:
        """Export the full classification chain for one email as structured JSON-ready data."""
        email = self._get_email_with_trace_context(db=db, email_id=email_id)
        logs = self.log_service.list_email_logs(db=db, email_id=email_id)

        matched_rules = [
            self._serialize_log(log)
            for log in logs
            if log.step_name == LogStep.RULE_MATCH.value
        ]
        rule_evaluation = self._first_log_payload(logs=logs, step_name=LogStep.RULE_EVALUATION.value)
        conflict_detection = self._first_log_payload(logs=logs, step_name=LogStep.CONFLICT_CHECK.value)
        llm_result = self._first_log_payload(logs=logs, step_name=LogStep.LLM_DECISION.value)
        final_decision = self._first_log_payload(logs=logs, step_name=LogStep.FINAL_DECISION.value)

        return {
            "email": {
                "id": email.id,
                "sender": email.sender,
                "receiver": email.receiver,
                "subject": email.subject,
                "body": email.body,
                "attachments": email.attachments,
                "ground_truth_category": email.ground_truth_category,
                "process_status": email.process_status,
                "received_at": email.received_at.isoformat(),
            },
            "classification": (
                {
                    "id": email.classification.id,
                    "category_id": email.classification.category_id,
                    "category_name": email.classification.category_name,
                    "confidence": email.classification.confidence,
                    "source": email.classification.source,
                    "reasoning": email.classification.reasoning,
                    "created_at": email.classification.created_at.isoformat(),
                    "updated_at": email.classification.updated_at.isoformat(),
                }
                if email.classification is not None
                else None
            ),
            "matched_rules": matched_rules,
            "rule_evaluation": rule_evaluation,
            "conflict_detection": conflict_detection,
            "llm_result": llm_result,
            "final_decision": final_decision,
            "manual_corrections": [
                {
                    "id": correction.id,
                    "original_category_id": correction.original_category_id,
                    "original_category_name": correction.original_category.name,
                    "corrected_category_id": correction.corrected_category_id,
                    "corrected_category_name": correction.corrected_category.name,
                    "reasoning": correction.reasoning,
                    "created_at": correction.created_at.isoformat(),
                }
                for correction in email.manual_corrections
            ],
            "logs": [self._serialize_log(log) for log in logs],
        }

    def _get_email(self, db: Session, email_id: int) -> Email:
        stmt = (
            select(Email)
            .options(selectinload(Email.classification))
            .where(Email.id == email_id)
        )
        email = db.scalar(stmt)
        if email is None:
            raise EmailNotFoundError(f"Email {email_id} does not exist")
        return email

    def _get_email_with_trace_context(self, db: Session, email_id: int) -> Email:
        """Load one email with all relationships needed by the trace export."""
        stmt = (
            select(Email)
            .options(
                selectinload(Email.classification).selectinload(Classification.category),
                selectinload(Email.manual_corrections).selectinload(ManualCorrection.original_category),
                selectinload(Email.manual_corrections).selectinload(ManualCorrection.corrected_category),
            )
            .where(Email.id == email_id)
        )
        email = db.scalar(stmt)
        if email is None:
            raise EmailNotFoundError(f"Email {email_id} does not exist")
        return email

    def _get_active_category_map(self, db: Session) -> dict[str, Category]:
        """Return active categories keyed by name for fusion lookups."""
        categories = list(
            db.scalars(
                select(Category).where(Category.is_active.is_(True)).order_by(Category.id.asc())
            )
        )
        return {category.name: category for category in categories}

    def _get_manual_review_category(self, category_map: dict[str, Category]) -> Category:
        manual_review_category = category_map.get(settings.manual_review_category_name)
        if manual_review_category is None:
            raise CategoryNotFoundError(
                f"Category '{settings.manual_review_category_name}' does not exist"
            )
        return manual_review_category

    def _get_category_by_id(self, db: Session, category_id: int) -> Category:
        category = db.get(Category, category_id)
        if category is None:
            raise CategoryNotFoundError(f"Category {category_id} does not exist")
        return category

    def _fuse_decision(
        self,
        *,
        category_map: dict[str, Category],
        manual_review_category: Category,
        rule_result: RuleEvaluationResult,
        conflict_result: ConflictDetectionResult,
        llm_result: LLMResult | None,
    ) -> ClassificationDecision:
        """Fuse rule output and LLM suggestions into the final persisted decision."""
        if conflict_result.is_stable:
            return self._build_rule_decision(
                result=rule_result,
                conflict_result=conflict_result,
            )

        reasons_text = " ".join(conflict_result.reasons)
        suggested_category = (
            category_map.get(llm_result.suggested_category)
            if llm_result is not None and llm_result.suggested_category
            else None
        )

        if conflict_result.no_rule_hit:
            if llm_result is not None and llm_result.clear_decision and suggested_category is not None:
                return ClassificationDecision(
                    category_id=suggested_category.id,
                    category_name=suggested_category.name,
                    confidence=self._calculate_final_confidence(
                        rule_result=rule_result,
                        conflict_result=conflict_result,
                        source=ClassificationSource.LLM.value,
                        llm_result=llm_result,
                    ),
                    source=ClassificationSource.LLM.value,
                    reasoning=(
                        f"No rules matched, so the system relied on {llm_result.mode} LLM output. "
                        f"The LLM clearly suggested '{suggested_category.name}'. {llm_result.reasoning}"
                    ),
                )

            return ClassificationDecision(
                category_id=manual_review_category.id,
                category_name=manual_review_category.name,
                confidence=self._calculate_final_confidence(
                    rule_result=rule_result,
                    conflict_result=conflict_result,
                    source=ClassificationSource.LLM.value,
                    llm_result=llm_result,
                ),
                source=ClassificationSource.LLM.value,
                reasoning=(
                    "No rules matched and the LLM branch did not return a clear category, "
                    f"so the email is routed to manual review. {reasons_text}"
                ),
            )

        if llm_result is not None and llm_result.clear_decision and suggested_category is not None:
            return ClassificationDecision(
                category_id=suggested_category.id,
                category_name=suggested_category.name,
                confidence=self._calculate_final_confidence(
                    rule_result=rule_result,
                    conflict_result=conflict_result,
                    source=ClassificationSource.HYBRID.value,
                    llm_result=llm_result,
                ),
                source=ClassificationSource.HYBRID.value,
                reasoning=(
                    f"Rule result was unstable ({reasons_text}), so the system fused rule evidence with the "
                    f"{llm_result.mode} LLM suggestion '{suggested_category.name}'. {llm_result.reasoning}"
                ),
            )

        return ClassificationDecision(
            category_id=manual_review_category.id,
            category_name=manual_review_category.name,
            confidence=self._calculate_final_confidence(
                rule_result=rule_result,
                conflict_result=conflict_result,
                source=ClassificationSource.HYBRID.value,
                llm_result=llm_result,
            ),
            source=ClassificationSource.HYBRID.value,
            reasoning=(
                "Rule evidence was unstable and the LLM branch remained ambiguous, "
                f"so the email is routed to manual review. {reasons_text}"
            ),
        )

    def _build_rule_decision(
        self,
        *,
        result: RuleEvaluationResult,
        conflict_result: ConflictDetectionResult,
    ) -> ClassificationDecision:
        """Build the final decision when rules are considered stable enough."""
        if result.top_category_id is None or result.top_category_name is None:
            raise CategoryNotFoundError("No top category is available for rule-only classification")

        matched_rule_names = ", ".join(hit.rule_name for hit in result.matched_rules)
        stability_reason = (
            f"Top score {result.top_score} and score gap {conflict_result.score_gap} both meet the thresholds."
        )
        return ClassificationDecision(
            category_id=result.top_category_id,
            category_name=result.top_category_name,
            confidence=self._calculate_final_confidence(
                rule_result=result,
                conflict_result=conflict_result,
                source=ClassificationSource.RULE.value,
                llm_result=None,
            ),
            source=ClassificationSource.RULE.value,
            reasoning=(
                f"Rule engine selected '{result.top_category_name}' with score {result.top_score}. "
                f"{stability_reason} Matched rules: {matched_rule_names}."
            ),
        )

    def _calculate_final_confidence(
        self,
        *,
        rule_result: RuleEvaluationResult,
        conflict_result: ConflictDetectionResult,
        source: str,
        llm_result: LLMResult | None,
    ) -> float:
        """Calculate a simple, explainable confidence score for the final decision.

        The calculation is intentionally rule-based so it stays easy to explain in
        documentation and logs:
        - `top_score_factor` rewards a strong winning rule score.
        - `gap_factor` rewards a clear margin over the runner-up category.
        - `llm_factor` rewards a strong LLM suggestion when the LLM participates.
        - `high_risk_conflict` applies a penalty because contradictory signals reduce certainty.
        """
        if source == ClassificationSource.MANUAL.value:
            return 1.0

        top_score_factor = min(
            rule_result.top_score / max(settings.rule_score_threshold * 2, 1),
            1.0,
        )
        gap_factor = min(
            max(conflict_result.score_gap, 0) / max(settings.rule_score_diff_threshold * 2, 1),
            1.0,
        )
        llm_factor = llm_result.confidence if llm_result is not None else 0.0

        if source == ClassificationSource.RULE.value:
            confidence = 0.45 + 0.3 * top_score_factor + 0.2 * gap_factor
        elif source == ClassificationSource.LLM.value:
            confidence = 0.25 + 0.55 * llm_factor + 0.1 * top_score_factor
        else:
            confidence = 0.3 + 0.2 * top_score_factor + 0.15 * gap_factor + 0.25 * llm_factor

        if conflict_result.high_risk_pairs:
            confidence -= 0.15
        if llm_result is not None and not llm_result.clear_decision:
            confidence -= 0.1

        return round(min(max(confidence, 0.1), 0.98), 2)

    def _upsert_classification(
        self,
        db: Session,
        email: Email,
        decision: ClassificationDecision,
    ) -> Classification:
        """Create or update the stored classification for one email."""
        classification = email.classification
        if classification is None:
            classification = Classification(
                email_id=email.id,
                category_id=decision.category_id,
                confidence=decision.confidence,
                source=decision.source,
                reasoning=decision.reasoning,
            )
            db.add(classification)
            email.classification = classification
        else:
            classification.category_id = decision.category_id
            classification.confidence = decision.confidence
            classification.source = decision.source
            classification.reasoning = decision.reasoning
        db.flush()
        return classification

    def _get_classification_with_email(self, db: Session, classification_id: int) -> Classification:
        stmt = (
            select(Classification)
            .options(selectinload(Classification.email), selectinload(Classification.category))
            .where(Classification.id == classification_id)
        )
        classification = db.scalar(stmt)
        if classification is None:
            raise ClassificationNotFoundError(f"Classification {classification_id} does not exist")
        return classification

    def _first_log_payload(self, *, logs: list[ClassificationLog], step_name: str) -> dict | None:
        """Return the first log serialized payload for one step."""
        for log in logs:
            if log.step_name == step_name:
                return self._serialize_log(log)
        return None

    def _serialize_log(self, log: ClassificationLog) -> dict:
        """Convert one log row into a JSON-ready dictionary."""
        return {
            "id": log.id,
            "step_name": log.step_name,
            "matched_rule_name": log.matched_rule_name,
            "score_snapshot": log.score_snapshot,
            "details": log.details,
            "llm_called": log.llm_called,
            "decision_source": log.decision_source,
            "message": log.message,
            "created_at": log.created_at.isoformat(),
        }
