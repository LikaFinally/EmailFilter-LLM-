from __future__ import annotations

import unittest

from app.services.conflict_detector import ConflictDetector
from app.services.rule_engine import RuleEvaluationResult, RuleHit


class ConflictDetectorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = ConflictDetector()
        self.category_names = {
            1: "学校通知",
            2: "求职招聘",
            3: "银行财务",
            5: "垃圾可疑",
        }

    def test_no_rule_hit_triggers_llm(self) -> None:
        result = RuleEvaluationResult(
            matched_rules=[],
            category_scores={1: 0, 2: 0},
            category_names={1: "学校通知", 2: "求职招聘"},
            top_category_id=None,
            top_category_name=None,
            top_score=0,
            second_score=0,
        )
        conflict = self.detector.detect(result)
        self.assertTrue(conflict.llm_required)
        self.assertTrue(conflict.no_rule_hit)

    def test_low_top_score_triggers_llm(self) -> None:
        result = RuleEvaluationResult(
            matched_rules=[self._make_hit("学校通知")],
            category_scores={1: 5, 2: 0},
            category_names={1: "学校通知", 2: "求职招聘"},
            top_category_id=1,
            top_category_name="学校通知",
            top_score=5,
            second_score=0,
        )
        conflict = self.detector.detect(result)
        self.assertTrue(conflict.llm_required)
        self.assertTrue(conflict.top_score_below_threshold)

    def test_small_score_gap_triggers_llm(self) -> None:
        result = RuleEvaluationResult(
            matched_rules=[self._make_hit("学校通知"), self._make_hit("求职招聘")],
            category_scores={1: 8, 2: 7},
            category_names={1: "学校通知", 2: "求职招聘"},
            top_category_id=1,
            top_category_name="学校通知",
            top_score=8,
            second_score=7,
        )
        conflict = self.detector.detect(result)
        self.assertTrue(conflict.llm_required)
        self.assertTrue(conflict.score_gap_below_threshold)

    def test_high_risk_pairs_trigger_llm(self) -> None:
        result = RuleEvaluationResult(
            matched_rules=[self._make_hit("银行财务"), self._make_hit("垃圾可疑")],
            category_scores={3: 8, 5: 8},
            category_names={3: "银行财务", 5: "垃圾可疑"},
            top_category_id=3,
            top_category_name="银行财务",
            top_score=8,
            second_score=8,
        )
        conflict = self.detector.detect(result)
        self.assertTrue(conflict.llm_required)
        self.assertTrue(conflict.high_risk_pairs)

    def _make_hit(self, category_name: str) -> RuleHit:
        category_id = next(key for key, value in self.category_names.items() if value == category_name)
        return RuleHit(
            rule_id=1,
            rule_name=f"{category_name}-rule",
            category_id=category_id,
            category_name=category_name,
            condition_type="subject",
            match_method="contains",
            condition_value="x",
            weight=1,
            priority=1,
        )


if __name__ == "__main__":
    unittest.main()
