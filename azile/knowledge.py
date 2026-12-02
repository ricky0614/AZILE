"""知識ベース（data/ 配下の YAML）の読み込み。

シナリオ・キーワード辞書・状態変化ルール・評価ルールはプログラムと分けて
data/ で管理する。ここではそれを読み込んで型付きのオブジェクトにする。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from azile.models import Label, Stage

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------- キーワード辞書


@dataclass
class KeywordEntry:
    label: Label
    priority: int
    keywords: list[str]
    negations: list[str] = field(default_factory=list)
    negations_right_after: list[str] = field(default_factory=list)
    negated_label: Label | None = None
    exclude: list[str] = field(default_factory=list)


def load_keywords(path: Path | None = None) -> list[KeywordEntry]:
    """priority の昇順に並べたキーワード辞書を返す。"""
    raw = _load_yaml(path or DATA_DIR / "keywords.yaml")
    entries = [
        KeywordEntry(
            label=Label(name),
            priority=v["priority"],
            keywords=v["keywords"],
            negations=v.get("negations", []),
            negations_right_after=v.get("negations_right_after", []),
            negated_label=Label(v["negated_label"]) if v.get("negated_label") else None,
            exclude=v.get("exclude", []),
        )
        for name, v in raw["labels"].items()
    ]
    return sorted(entries, key=lambda e: e.priority)


# ---------------------------------------------------------------- 状態変化ルール


@dataclass
class Effect:
    trust: int = 0
    emotion: int = 0


@dataclass
class StageRule:
    stage: Stage
    trust_below: int | None = None
    trust_at_least: int | None = None
    emotion_below: int | None = None
    emotion_at_least: int | None = None

    def matches(self, trust: int, emotion: int = 0) -> bool:
        if self.trust_below is not None and not trust < self.trust_below:
            return False
        if self.trust_at_least is not None and not trust >= self.trust_at_least:
            return False
        if self.emotion_below is not None and not emotion < self.emotion_below:
            return False
        if self.emotion_at_least is not None and not emotion >= self.emotion_at_least:
            return False
        return True


@dataclass
class StreakRule:
    """同じ種類の発話が連続したときに加える効果（例: 質問攻め）。"""

    labels: list[Label]
    at_least: int
    effect: Effect


@dataclass
class HistoryRules:
    """直近の発話履歴を使うルール。window=0 なら履歴を使わない。"""

    window: int = 0
    # 同じラベルが n 回連続したときの効果の割合（%）。末尾の値はそれ以降にも使う
    repetition_labels: list[Label] = field(default_factory=list)
    repetition_percent: list[int] = field(default_factory=list)
    streaks: list[StreakRule] = field(default_factory=list)
    # 受け止め（after）の直後の質問・助言（labels）に加える効果
    follow_up_after: list[Label] = field(default_factory=list)
    follow_up_labels: list[Label] = field(default_factory=list)
    follow_up_effect: Effect = field(default_factory=Effect)
    # 直近 window 内に批判があると blocked_stage に進めず fallback_stage に留まる
    memory_labels: list[Label] = field(default_factory=list)
    memory_blocked_stage: Stage | None = None
    memory_fallback_stage: Stage | None = None
    # 反発から抜けるには、受容的な発話（labels）が consecutive 回続く必要がある
    resistant_exit_labels: list[Label] = field(default_factory=list)
    resistant_exit_consecutive: int = 0


def _labels(values: list[str] | None) -> list[Label]:
    return [Label(v) for v in values or []]


def _load_history_rules(raw: dict[str, Any] | None) -> HistoryRules:
    if not raw:
        return HistoryRules()
    repetition = raw.get("repetition", {})
    follow_up = raw.get("follow_up", {})
    memory = raw.get("criticism_memory", {})
    resistant_exit = raw.get("resistant_exit", {})
    return HistoryRules(
        window=raw["window"],
        repetition_labels=_labels(repetition.get("labels")),
        repetition_percent=repetition.get("percent_by_streak", []),
        streaks=[
            StreakRule(_labels(s["labels"]), s["at_least"], Effect(**s["effect"]))
            for s in raw.get("streaks", [])
        ],
        follow_up_after=_labels(follow_up.get("after")),
        follow_up_labels=_labels(follow_up.get("labels")),
        follow_up_effect=Effect(**follow_up.get("effect", {})),
        memory_labels=_labels(memory.get("labels")),
        memory_blocked_stage=Stage(memory["blocked_stage"]) if memory else None,
        memory_fallback_stage=Stage(memory["fallback_stage"]) if memory else None,
        resistant_exit_labels=_labels(resistant_exit.get("labels")),
        resistant_exit_consecutive=resistant_exit.get("consecutive", 0),
    )


@dataclass
class DialogueRules:
    initial_trust: int
    initial_emotion: int
    effects: dict[Label, Effect]
    early_advice_trust_below: int
    early_advice_effect: Effect
    stages: list[StageRule]
    max_turns: int
    history: HistoryRules = field(default_factory=HistoryRules)


def load_dialogue_rules(path: Path | None = None) -> DialogueRules:
    raw = _load_yaml(path or DATA_DIR / "dialogue_rules.yaml")
    return DialogueRules(
        initial_trust=raw["initial"]["trust"],
        initial_emotion=raw["initial"]["emotion"],
        effects={Label(k): Effect(**v) for k, v in raw["effects"].items()},
        early_advice_trust_below=raw["early_advice"]["trust_below"],
        early_advice_effect=Effect(**raw["early_advice"]["effect"]),
        stages=[
            StageRule(
                stage=Stage(s["stage"]),
                trust_below=s.get("trust_below"),
                trust_at_least=s.get("trust_at_least"),
                emotion_below=s.get("emotion_below"),
                emotion_at_least=s.get("emotion_at_least"),
            )
            for s in raw["stages"]
        ],
        max_turns=raw["max_turns"],
        history=_load_history_rules(raw.get("history")),
    )


# ---------------------------------------------------------------- 評価ルール


@dataclass
class CategoryRule:
    key: str
    name: str
    max_score: int
    type: str  # "ratio" | "penalty"
    good: str
    improve: str
    labels: list[Label] = field(default_factory=list)
    full_ratio: float = 1.0
    target: str = "labels"  # penalty のみ: "labels" | "early_advice"
    per_occurrence: int = 0


@dataclass
class EvaluationRules:
    good_at: float
    improve_below: float
    categories: list[CategoryRule]
    turn_feedback: dict[str, str]
    outcome_feedback: dict[Stage, dict[str, str]]


def load_evaluation_rules(path: Path | None = None) -> EvaluationRules:
    raw = _load_yaml(path or DATA_DIR / "evaluation_rules.yaml")
    categories = []
    for c in raw["categories"]:
        c = dict(c)
        c["labels"] = [Label(lbl) for lbl in c.get("labels", [])]
        categories.append(CategoryRule(**c))
    return EvaluationRules(
        good_at=raw["good_at"],
        improve_below=raw["improve_below"],
        categories=categories,
        turn_feedback=raw.get("turn_feedback", {}),
        outcome_feedback={Stage(k): v for k, v in raw.get("outcome_feedback", {}).items()},
    )


# ---------------------------------------------------------------- シナリオ


@dataclass
class Scenario:
    id: str
    title: str
    description: str
    consultant_name: str
    consultant_profile: str
    opening: str
    stage_entry: dict[Stage, str]
    # responses[段階][ラベル or "default"] = 返答候補
    responses: dict[Stage, dict[str, list[str]]]


def load_scenario(path: Path) -> Scenario:
    raw = _load_yaml(path)
    return Scenario(
        id=raw["id"],
        title=raw["title"],
        description=raw["description"],
        consultant_name=raw["consultant"]["name"],
        consultant_profile=raw["consultant"]["profile"],
        opening=raw["opening"],
        stage_entry={Stage(k): v for k, v in raw.get("stage_entry", {}).items()},
        responses={Stage(k): v for k, v in raw["responses"].items()},
    )


def load_all_scenarios(directory: Path | None = None) -> list[Scenario]:
    directory = directory or DATA_DIR / "scenarios"
    return [load_scenario(p) for p in sorted(directory.glob("*.yaml"))]
