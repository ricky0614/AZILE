"""評価: 対話全体を項目ごとに採点し、フィードバックを作る。

ルールは data/evaluation_rules.yaml に従う。
"""

from __future__ import annotations

from collections.abc import Callable

from azile.knowledge import CategoryRule, EvaluationRules
from azile.models import CategoryScore, EvaluationResult, Feedback, Label, Turn

# Turn が「信頼関係ができる前の助言」かどうかを判定する関数
EarlyAdviceCheck = Callable[[Turn], bool]


class Evaluator:
    def __init__(self, rules: EvaluationRules, is_early_advice: EarlyAdviceCheck):
        self.rules = rules
        self._is_early_advice = is_early_advice

    def _matches(self, rule: CategoryRule, turn: Turn) -> bool:
        if rule.type == "penalty" and rule.target == "early_advice":
            return self._is_early_advice(turn)
        return turn.classification.label in rule.labels

    def _score(self, rule: CategoryRule, turns: list[Turn]) -> int:
        hits = sum(1 for t in turns if self._matches(rule, t))
        if rule.type == "ratio":
            if not turns:
                return 0
            ratio = hits / len(turns)
            return round(rule.max_score * min(ratio / rule.full_ratio, 1.0))
        if rule.type == "penalty":
            return max(rule.max_score - hits * rule.per_occurrence, 0)
        raise ValueError(f"unknown category type: {rule.type}")

    def evaluate(self, turns: list[Turn]) -> EvaluationResult:
        categories: list[CategoryScore] = []
        feedback: list[Feedback] = []

        for rule in self.rules.categories:
            score = self._score(rule, turns)
            categories.append(CategoryScore(rule.key, rule.name, score, rule.max_score))
            ratio = score / rule.max_score if rule.max_score else 0
            if ratio >= self.rules.good_at:
                feedback.append(Feedback("good", rule.good))
            elif ratio < self.rules.improve_below:
                feedback.append(Feedback("improve", rule.improve))

        feedback.extend(self._turn_feedback(turns))
        feedback.extend(self._outcome_feedback(turns))

        return EvaluationResult(
            total=sum(c.score for c in categories),
            max_total=sum(c.max_score for c in categories),
            categories=categories,
            feedback=feedback,
        )

    def _turn_feedback(self, turns: list[Turn]) -> list[Feedback]:
        templates = self.rules.turn_feedback
        result = []
        for t in turns:
            n = t.index + 1
            if "early_advice" in templates and self._is_early_advice(t):
                result.append(Feedback("improve", templates["early_advice"].format(n=n), t.index))
            if "criticism" in templates and t.classification.label == Label.CRITICISM:
                result.append(Feedback("improve", templates["criticism"].format(n=n), t.index))
        return result

    def _outcome_feedback(self, turns: list[Turn]) -> list[Feedback]:
        reached = {t.state_after.stage for t in turns}
        return [
            Feedback(v["kind"], v["message"])
            for stage, v in self.rules.outcome_feedback.items()
            if stage in reached
        ]
