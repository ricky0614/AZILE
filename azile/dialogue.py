"""対話設計: 相談者の内部状態（信頼度・感情・段階）の更新。

ルールは data/dialogue_rules.yaml に従う。
"""

from __future__ import annotations

from dataclasses import replace

from azile.knowledge import DialogueRules, Effect
from azile.models import Classification, ConsultantState, Label, Stage


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


class DialogueManager:
    def __init__(self, rules: DialogueRules):
        self.rules = rules

    def initial_state(self) -> ConsultantState:
        trust = self.rules.initial_trust
        emotion = self.rules.initial_emotion
        return ConsultantState(
            trust=trust,
            emotion=emotion,
            stage=self.decide_stage(trust, emotion),
        )

    def is_early_advice(self, classification: Classification, state: ConsultantState) -> bool:
        """信頼関係ができる前の助言かどうか。"""
        labels = set(classification.matched_labels or [classification.label])
        return Label.ADVICE in labels and state.trust < self.rules.early_advice_trust_below

    def decide_stage(self, trust: int, emotion: int = 0) -> Stage:
        for rule in self.rules.stages:
            if rule.matches(trust, emotion):
                return rule.stage
        return Stage.GUARDED

    def next_state(self, state: ConsultantState, classification: Classification) -> ConsultantState:
        label = classification.label
        history = self.rules.history
        labels = (*state.recent_labels, label)  # 古い順。末尾が今回の発話

        effect = self.rules.effects.get(label)
        percent = self._repetition_percent(labels)
        d_trust = (effect.trust if effect else 0) * percent // 100
        d_emotion = (effect.emotion if effect else 0) * percent // 100
        if self.is_early_advice(classification, state):
            d_trust += self.rules.early_advice_effect.trust
            d_emotion += self.rules.early_advice_effect.emotion
        for extra in self._history_effects(labels):
            d_trust += extra.trust
            d_emotion += extra.emotion

        trust = _clamp(state.trust + d_trust, 0, 100)
        emotion = _clamp(state.emotion + d_emotion, -100, 100)
        stage = self._adjust_stage_by_history(self.decide_stage(trust, emotion), state, labels)
        return replace(
            state,
            trust=trust,
            emotion=emotion,
            stage=stage,
            turn=state.turn + 1,
            recent_labels=labels[-history.window :] if history.window > 0 else (),
        )

    # ---------------------------------------------------------- 対話履歴ルール

    @staticmethod
    def _streak(labels: tuple[Label, ...], targets: list[Label] | None = None) -> int:
        """末尾から数えて、同じラベル（targets 指定時はその集合）が何回続くか。"""
        if not labels:
            return 0
        allowed = set(targets) if targets is not None else {labels[-1]}
        count = 0
        for lbl in reversed(labels):
            if lbl not in allowed:
                break
            count += 1
        return count

    def _repetition_percent(self, labels: tuple[Label, ...]) -> int:
        """同じ受容的応答の繰り返しで効き目を下げる割合（%）。"""
        history = self.rules.history
        if labels[-1] not in history.repetition_labels or not history.repetition_percent:
            return 100
        streak = self._streak(labels)
        index = min(streak, len(history.repetition_percent)) - 1
        return history.repetition_percent[index]

    def _history_effects(self, labels: tuple[Label, ...]) -> list[Effect]:
        """連続（質問攻めなど）と、受け止めた後の質問・助言による追加効果。"""
        history = self.rules.history
        extras = [
            rule.effect
            for rule in history.streaks
            if labels[-1] in rule.labels and self._streak(labels, rule.labels) >= rule.at_least
        ]
        if (
            len(labels) >= 2
            and labels[-1] in history.follow_up_labels
            and labels[-2] in history.follow_up_after
        ):
            extras.append(history.follow_up_effect)
        return extras

    def _adjust_stage_by_history(
        self, stage: Stage, before: ConsultantState, labels: tuple[Label, ...]
    ) -> Stage:
        """数値だけで決めた段階を、直近の発話履歴で補正する。"""
        history = self.rules.history
        # 反発からは、受容的な応答が続くまで抜けない
        if (
            before.stage == Stage.RESISTANT
            and stage != Stage.RESISTANT
            and history.resistant_exit_consecutive > 0
            and self._streak(labels, history.resistant_exit_labels)
            < history.resistant_exit_consecutive
        ):
            return Stage.RESISTANT
        # 直近に批判されていると本音までは話さない
        recent = labels[-history.window :] if history.window > 0 else ()
        if (
            stage == history.memory_blocked_stage
            and history.memory_fallback_stage is not None
            and any(lbl in history.memory_labels for lbl in recent)
        ):
            return history.memory_fallback_stage
        return stage

    def is_finished(self, state: ConsultantState) -> bool:
        return state.turn >= self.rules.max_turns
