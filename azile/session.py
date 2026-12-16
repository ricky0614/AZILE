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
from azile.models import (
    Classification,
    ClassifiedSegment,
    ConsultantState,
    EvaluationResult,
    Turn,
)
from azile.responder import Responder


def _segment_classification(segment: ClassifiedSegment) -> Classification:
    """1文分の分類結果を、状態更新・返答に渡す Classification にする。"""
    return Classification(
        label=segment.label,
        matched_keywords=segment.matched_keywords,
        matched_labels=segment.matched_labels,
    )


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
            segments = turn.classification.segments
            if not segments:
                return [self.dialogue.is_early_advice(turn.classification, turn.state_before)]
            # 各文の直前の状態（実際の対話と同じ計算で求める）
            states = self.dialogue.segment_states(turn.state_before, turn.classification)
            befores = [turn.state_before, *states[:-1]]
            return [
                self.dialogue.is_early_advice(_segment_classification(segment), state)
                for segment, state in zip(segments, befores, strict=True)
            ]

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
        states = self.dialogue.segment_states(before, classification)
        befores = [before, *states[:-1]]
        segments = [
            (_segment_classification(segment), seg_before, seg_after, segment.text)
            for segment, seg_before, seg_after in zip(
                classification.segments, befores, states, strict=True
            )
        ]
        # 文ごとの返答をつなげるのではなく、発言全体で1つの返答にまとめる
        reply = self.responder.reply_turn(segments)
        after = replace(states[-1], turn=before.turn + 1)
        turn = Turn(len(self.turns), user_text, classification, reply, before, after)
        self.turns.append(turn)
        self.state = after
        return turn

    def evaluate(self) -> EvaluationResult:
        return self.evaluator.evaluate(self.turns)
