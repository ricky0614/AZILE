"""評価: 対話全体を項目ごとに採点し、フィードバックを作る。

ルールは data/evaluation_rules.yaml に従う。
"""

from __future__ import annotations

from collections.abc import Callable

from azile.knowledge import CategoryRule, EvaluationRules
from azile.models import CategoryScore, EvaluationResult, Feedback, Label, Turn

# Turn が「信頼関係ができる前の助言」かどうかを判定する関数
EarlyAdviceCheck = Callable[[Turn], list[bool]]


class Evaluator:
    def __init__(self, rules: EvaluationRules, is_early_advice: EarlyAdviceCheck):
        self.rules = rules
        self._is_early_advice = is_early_advice

    @staticmethod
    def _segment_labels(turn: Turn) -> list[set[Label]]:
        if turn.classification.segments:
            return [
                set(segment.matched_labels or [segment.label])
                for segment in turn.classification.segments
            ]
        return [set(turn.classification.matched_labels or [turn.classification.label])]

    def _turn_units(self, turn: Turn) -> list[tuple[set[Label], bool]]:
        labels = self._segment_labels(turn)
        early_advice = self._is_early_advice(turn)
        if len(labels) != len(early_advice):
            raise ValueError("early-advice results must match the classification segments")
        return list(zip(labels, early_advice, strict=True))

    @staticmethod
    def _matches(rule: CategoryRule, labels: set[Label], early_advice: bool) -> bool:
        if rule.type == "penalty" and rule.target == "early_advice":
            return early_advice
        return bool(labels.intersection(rule.labels))

    def _score(self, rule: CategoryRule, turns: list[Turn]) -> int:
        # 発話ごとのsegmentを評価単位にする。空の対話は全項目0点。
        units = [unit for turn in turns for unit in self._turn_units(turn)]
        if not units:
            return 0
        hits = sum(1 for labels, early in units if self._matches(rule, labels, early))
        if rule.type == "ratio":
            ratio = hits / len(units)
            return round(rule.max_score * min(ratio / rule.full_ratio, 1.0))
        if rule.type == "penalty":
            return max(rule.max_score - hits * rule.per_occurrence, 0)
        raise ValueError(f"unknown category type: {rule.type}")

    def evaluate(self, turns: list[Turn]) -> EvaluationResult:
        categories: list[CategoryScore] = []
        feedback: list[Feedback] = []
        used_labels = {
            label for t in turns for labels in self._segment_labels(t) for label in labels
        }

        for rule in self.rules.categories:
            score = self._score(rule, turns)
            categories.append(CategoryScore(rule.key, rule.name, score, rule.max_score))
            ratio = score / rule.max_score if rule.max_score else 0
            if ratio >= self.rules.good_at:
                # 減点がないだけでほめないよう、根拠になる発話があるときだけ good を出す。
                if not rule.good_requires or used_labels.intersection(rule.good_requires):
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
        praised_labels: set[Label] = set()
        positive_labels = (Label.EMPATHY, Label.PARAPHRASE, Label.PROBE)
        for t in turns:
            n = t.index + 1
            labels = set().union(*self._segment_labels(t))
            if "early_advice" in templates and any(self._is_early_advice(t)):
                result.append(Feedback("improve", templates["early_advice"].format(n=n), t.index))
            if "criticism" in templates and Label.CRITICISM in labels:
                result.append(Feedback("improve", templates["criticism"].format(n=n), t.index))
            if Label.CRITICISM not in labels:
                for label in positive_labels:
                    key = f"good_{label.value}"
                    if label in labels and label not in praised_labels and key in templates:
                        result.append(Feedback("good", templates[key].format(n=n), t.index))
                        praised_labels.add(label)
        return result

    def _outcome_feedback(self, turns: list[Turn]) -> list[Feedback]:
        reached = {t.state_after.stage for t in turns}
        return [
            Feedback(v["kind"], v["message"])
            for stage, v in self.rules.outcome_feedback.items()
            if stage in reached
        ]
