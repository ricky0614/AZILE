"""対話設計: 相談者の内部状態（信頼度・感情・段階）の更新。

ルールは data/dialogue_rules.yaml に従う。
"""

from __future__ import annotations

from dataclasses import replace

from azile.knowledge import DialogueRules
from azile.models import Classification, ConsultantState, Label, Stage

# 傾聴として良い発話のラベル（複合発話のおまけの対象）
_LISTENING_LABELS = {Label.EMPATHY, Label.PARAPHRASE, Label.PROBE}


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
        """1回の発言を反映し、ターン数を1つ進める。"""
        current = self.segment_states(state, classification)[-1]
        return replace(current, turn=state.turn + 1)

    def segment_states(
        self, state: ConsultantState, classification: Classification
    ) -> list[ConsultantState]:
        """1回の発言を文の順に反映し、各文のあとの状態を返す。ターン数は進めない。

        「その他」の減点は1回の発言につき最大1回にする。発言がすべて「その他」の
        ときだけ最後の文で減点し、ほかのラベルと混ざった発言では減点しない。
        """
        segments = [
            Classification(
                label=segment.label,
                matched_keywords=segment.matched_keywords,
                matched_labels=segment.matched_labels,
            )
            for segment in classification.segments
        ] or [classification]
        all_other = all(segment.label == Label.OTHER for segment in segments)
        states = []
        current = state
        for i, segment in enumerate(segments):
            is_last = i == len(segments) - 1
            current = self.next_segment_state(
                current,
                segment,
                apply_other_penalty=all_other and is_last,
            )
            states.append(current)
        return states

    def next_segment_state(
        self,
        state: ConsultantState,
        classification: Classification,
        *,
        apply_other_penalty: bool = True,
    ) -> ConsultantState:
        """1文分の効果を適用する。セッションのターン数はここでは進めない。

        apply_other_penalty: False なら「その他」の効果をかけない。複数文の発言では
        segment_states が、発言1回につき最大1回になるように指定する。
        """
        effect = self.rules.effects.get(classification.label)
        if classification.label == Label.OTHER and not apply_other_penalty:
            effect = None
        d_trust = effect.trust if effect else 0
        d_emotion = effect.emotion if effect else 0
        labels = set(classification.matched_labels or [classification.label])
        # 助言・批判を含む混合発話は相談者が傷つく可能性があるため、良い要素の加点はしない。
        if not labels & {Label.ADVICE, Label.CRITICISM}:
            extras = {lbl for lbl in labels if lbl != classification.label}
            n_extra = len(extras & _LISTENING_LABELS)
            d_trust += self.rules.extra_label_bonus.trust * n_extra
            d_emotion += self.rules.extra_label_bonus.emotion * n_extra
        if self.is_early_advice(classification, state):
            d_trust += self.rules.early_advice_effect.trust
            d_emotion += self.rules.early_advice_effect.emotion

        trust = _clamp(state.trust + d_trust, 0, 100)
        emotion = _clamp(state.emotion + d_emotion, -100, 100)
        return replace(
            state,
            trust=trust,
            emotion=emotion,
            stage=self.decide_stage(trust, emotion),
        )

    def is_finished(self, state: ConsultantState) -> bool:
        return state.turn >= self.rules.max_turns
