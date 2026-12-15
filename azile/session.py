"""対話セッション: 各モジュールを組み合わせて、入力から評価までを通す。

UI（app.py）やテストはこのクラスだけを使えばよい。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from azile.classifier import Classifier
from azile.dialogue import DialogueManager
from azile.evaluator import Evaluator
from azile.knowledge import (
    DialogueRules,
    EvaluationRules,
    KeywordEntry,
    Scenario,
    load_dialogue_rules,
    load_evaluation_rules,
    load_keywords,
)
from azile.models import Classification, ConsultantState, EvaluationResult, Label, Turn
from azile.responder import Responder


@dataclass
class Knowledge:
    """セッションが参照するデータ一式。"""

    keywords: list[KeywordEntry]
    dialogue_rules: DialogueRules
    evaluation_rules: EvaluationRules

    @classmethod
    def load_default(cls) -> Knowledge:
        return cls(load_keywords(), load_dialogue_rules(), load_evaluation_rules())


@dataclass
class Session:
    scenario: Scenario
    knowledge: Knowledge
    turns: list[Turn] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.classifier = Classifier(self.knowledge.keywords)
        self.dialogue = DialogueManager(self.knowledge.dialogue_rules)
        self.responder = Responder(
            self.scenario,
            self.knowledge.dialogue_rules.response_emotion_bands,
        )

        def early_advice_by_segment(turn: Turn) -> list[bool]:
            state = turn.state_before
            segments = turn.classification.segments
            if not segments:
                return [self.dialogue.is_early_advice(turn.classification, state)]
            results = []
            for segment in segments:
                classification = Classification(
                    label=segment.label,
                    matched_keywords=segment.matched_keywords,
                    matched_labels=segment.matched_labels,
                )
                results.append(self.dialogue.is_early_advice(classification, state))
                state = self.dialogue.next_segment_state(state, classification)
            return results

        self.evaluator = Evaluator(
            self.knowledge.evaluation_rules,
            is_early_advice=early_advice_by_segment,
        )
        self.state: ConsultantState = self.dialogue.initial_state()
        self.opening: str = self.responder.opening()

    @property
    def finished(self) -> bool:
        return self.dialogue.is_finished(self.state)

    @property
    def max_turns(self) -> int:
        """画面側へ公開する対話上限。内部のルールオブジェクトは直接触らせない。"""
        return self.knowledge.dialogue_rules.max_turns

    def send(self, user_text: str) -> Turn:
        """ユーザの発話を受け取り、相談者の返答を返す。"""
        if self.finished:
            raise RuntimeError("この対話はすでに終了しています")
        if not user_text.strip():
            raise ValueError("発話は空にできません")
        classification = self.classifier.classify(user_text)
        before = self.state
        current = before
        # 状態は文ごとに更新する。返答は「その他」（相づち）以外の文にだけ作る。
        # すべて「その他」なら最後の文にだけ返す（相づちの 1 文ずつに返答を重ねない）。
        segments = classification.segments
        has_meaningful = any(segment.label != Label.OTHER for segment in segments)
        replies = []
        unanswered_from = before  # まだ返答していない文が始まった時点の状態
        for i, segment in enumerate(segments):
            segment_classification = Classification(
                label=segment.label,
                matched_keywords=segment.matched_keywords,
                matched_labels=segment.matched_labels,
            )
            after_segment = self.dialogue.next_segment_state(current, segment_classification)
            is_last = i == len(segments) - 1
            stage_changed = after_segment.stage != unanswered_from.stage
            if (
                segment.label != Label.OTHER
                or (is_last and not has_meaningful)
                or (is_last and stage_changed)
            ):
                # 飛ばした相づちで段階が変わっていても気づけるよう、
                # 返答していない文が始まった時点の状態を before として渡す
                replies.append(
                    self.responder.reply(
                        segment_classification, unanswered_from, after_segment, segment.text
                    )
                )
                unanswered_from = after_segment
            current = after_segment
        after = replace(current, turn=before.turn + 1)
        reply = self.responder.finish_turn(replies)
        turn = Turn(len(self.turns), user_text, classification, reply, before, after)
        self.turns.append(turn)
        self.state = after
        return turn

    def evaluate(self) -> EvaluationResult:
        return self.evaluator.evaluate(self.turns)
