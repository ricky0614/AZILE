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
    fallback_endings: list[str] = field(default_factory=list)
    fallback_exclude: list[str] = field(default_factory=list)
    weak_keywords: list[str] = field(default_factory=list)
    filler_words: list[str] = field(default_factory=list)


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
            fallback_endings=v.get("fallback_endings", []),
            fallback_exclude=v.get("fallback_exclude", []),
            weak_keywords=v.get("weak_keywords", []),
            filler_words=v.get("filler_words", []),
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
class DialogueRules:
    initial_trust: int
    initial_emotion: int
    effects: dict[Label, Effect]
    early_advice_trust_below: int
    early_advice_effect: Effect
    stages: list[StageRule]
    max_turns: int
    # 主ラベル以外に共感・確認・掘り下げも含む発話へのおまけ（1ラベルごと）
    extra_label_bonus: Effect = field(default_factory=Effect)
    response_emotion_bands: dict[str, int] = field(
        default_factory=lambda: {"unsettled_below": -20, "relieved_at_least": 20}
    )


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
        extra_label_bonus=Effect(**raw.get("extra_label_bonus", {})),
        response_emotion_bands=raw.get(
            "response_emotion_bands",
            {"unsettled_below": -20, "relieved_at_least": 20},
        ),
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
    good_requires: list[Label] = field(default_factory=list)  # どれか1つもなければ good を出さない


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
        c["good_requires"] = [Label(lbl) for lbl in c.get("good_requires", [])]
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
class Fact:
    """相談者が話せる事情（聞かれたら・心を開いたら話す内容）。"""

    id: str
    text: str  # 話すときのセリフ
    topics: list[str] = field(default_factory=list)  # これを含む発話で「聞かれた」とみなす
    min_trust: int = 0  # この信頼度以上でないと話さない
    short: str | None = None  # はい/いいえで答えられる質問への短い答え
    follow_up: str | None = None  # 直近の事情への文脈依存の追加質問に答える文
    hold: str | None = None  # 信頼度が足りないときのはぐらかし
    again: str | None = None  # 同じことをもう一度聞かれたとき
    volunteer: bool = True  # 聞かれなくても、話の流れで自分から話すか


@dataclass
class Scenario:
    """YAMLから読み込んだ相談者設定と、対話で開示する知識。"""

    id: str
    title: str
    description: str
    background: str  # 作成者向けの背景。UIやResponderには直接渡さない
    consultant_name: str
    consultant_profile: str
    opening: str
    # 段階に入った直後のセリフ。fact IDを指定すると、その事情を話したことになる
    stage_entry: dict[Stage, str]
    # responses[段階][ラベル or "default"] = 返答候補（相づち・反応。使い切ったら default → stuck）
    responses: dict[Stage, dict[str, list[str]]]
    facts: list[Fact] = field(default_factory=list)
    emotion_responses: dict[str, list[str]] = field(default_factory=dict)
    hold: list[str] = field(default_factory=list)  # 共通のはぐらかし
    stuck: list[str] = field(default_factory=list)  # 話すことが尽きたとき

    def fact(self, fact_id: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fact_id), None)


def load_scenario(path: Path) -> Scenario:
    raw = _load_yaml(path)
    facts = [Fact(**f) for f in raw.get("facts", [])]
    fact_ids = {fact.id for fact in facts}
    stage_entry = {}
    for stage_name, value in raw.get("stage_entry", {}).items():
        stage = Stage(stage_name)
        if isinstance(value, dict):
            if set(value) != {"fact"} or not isinstance(value["fact"], str):
                raise ValueError(f"{raw['id']}/{stage.value}: stage_entry fact must be a fact ID")
            fact_id = value["fact"]
            if fact_id not in fact_ids:
                raise ValueError(
                    f"{raw['id']}/{stage.value}: stage_entry references unknown fact '{fact_id}'"
                )
            stage_entry[stage] = fact_id
        elif isinstance(value, str):
            stage_entry[stage] = value
        else:
            raise ValueError(f"{raw['id']}/{stage.value}: stage_entry must be text or a fact ref")

    return Scenario(
        id=raw["id"],
        title=raw["title"],
        description=raw["description"],
        background=raw["background"],
        consultant_name=raw["consultant"]["name"],
        consultant_profile=raw["consultant"]["profile"],
        opening=raw["opening"],
        stage_entry=stage_entry,
        responses={Stage(k): v for k, v in raw["responses"].items()},
        facts=facts,
        emotion_responses=raw.get("emotion_responses", {}),
        hold=raw.get("hold", []),
        stuck=raw.get("stuck", []),
    )


def load_all_scenarios(directory: Path | None = None) -> list[Scenario]:
    directory = directory or DATA_DIR / "scenarios"
    return [load_scenario(p) for p in sorted(directory.glob("*.yaml"))]
