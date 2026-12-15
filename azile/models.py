"""モジュール間で共有するデータ型（チーム共通の「契約」）。

このファイルを変更すると全担当に影響します。
変更する場合は PR 説明に「共有ファイルへの影響」として明記してください。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Label(StrEnum):
    """ユーザ（聞き手）の発話の分類ラベル。"""

    EMPATHY = "empathy"  # 共感・受容
    PARAPHRASE = "paraphrase"  # 内容の確認・言い換え
    PROBE = "probe"  # 掘り下げ質問
    ADVICE = "advice"  # 助言
    CRITICISM = "criticism"  # 否定・批判
    OTHER = "other"  # 上記以外

    @property
    def display_name(self) -> str:
        return _LABEL_NAMES[self]


_LABEL_NAMES = {
    Label.EMPATHY: "共感・受容",
    Label.PARAPHRASE: "確認・言い換え",
    Label.PROBE: "掘り下げ質問",
    Label.ADVICE: "助言",
    Label.CRITICISM: "否定・批判",
    Label.OTHER: "その他",
}


class Stage(StrEnum):
    """相談者の会話の段階。信頼度によって遷移する。"""

    GUARDED = "guarded"  # 警戒・表面的な話のみ
    OPENING_UP = "opening_up"  # 詳しい事情を話し始める
    HONEST = "honest"  # 本音を話す
    RESISTANT = "resistant"  # 反発・心を閉ざす

    @property
    def display_name(self) -> str:
        return _STAGE_NAMES[self]


_STAGE_NAMES = {
    Stage.GUARDED: "様子見",
    Stage.OPENING_UP: "打ち明け始め",
    Stage.HONEST: "本音",
    Stage.RESISTANT: "反発",
}


@dataclass
class ClassifiedSegment:
    """1文分の分類結果と、その文中で検出したラベル。"""

    text: str
    label: Label
    matched_keywords: list[str] = field(default_factory=list)
    matched_labels: list[Label] = field(default_factory=list)


@dataclass
class Classification:
    """発話分類の結果。"""

    label: Label
    matched_keywords: list[str] = field(default_factory=list)
    # 複合発話で実際に検出した全ラベル。label は優先順位で選んだ主ラベル。
    matched_labels: list[Label] = field(default_factory=list)
    # 文ごとの分類。対話順序を保つため、入力順に格納する。
    segments: list[ClassifiedSegment] = field(default_factory=list)


@dataclass
class ConsultantState:
    """相談者の内部状態。

    trust: 信頼度 0〜100（高いほど心を開く）
    emotion: 感情 -100〜100（マイナス=不快・苛立ち、プラス=安心）
    """

    trust: int = 30
    emotion: int = 0
    stage: Stage = Stage.GUARDED
    turn: int = 0


@dataclass
class Turn:
    """1往復分の記録（ユーザ発話 → 相談者の返答）。"""

    index: int
    user_text: str
    classification: Classification
    reply: str
    state_before: ConsultantState
    state_after: ConsultantState


@dataclass
class CategoryScore:
    """評価項目ごとの点数。"""

    key: str
    name: str
    score: int
    max_score: int


@dataclass
class Feedback:
    """具体的なフィードバック文。"""

    kind: str  # "good" | "improve"
    message: str
    turn_index: int | None = None  # 特定の発話に紐づく場合


@dataclass
class EvaluationResult:
    """対話終了後の評価結果。"""

    total: int
    max_total: int
    categories: list[CategoryScore]
    feedback: list[Feedback]
