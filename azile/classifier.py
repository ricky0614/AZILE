"""入力理解: ユーザ（聞き手）の発話をラベルに分類する。

ルールはキーワード辞書（data/keywords.yaml）に従う。
"""

from __future__ import annotations

from azile.knowledge import KeywordEntry
from azile.models import Classification, Label

_QUESTION_ENDINGS = ("?", "？")


def normalize(text: str) -> str:
    """比較用に発話を正規化する（前後の空白除去・全角英数の統一など）。"""
    # TODO(入力理解): 表記ゆれ（ひらがな/カタカナ、敬体/常体など）への対応
    return text.strip().replace("　", " ")


class Classifier:
    def __init__(self, keywords: list[KeywordEntry]):
        # priority の昇順に並んでいる前提
        self._entries = keywords

    def classify(self, text: str) -> Classification:
        normalized = normalize(text)
        for entry in self._entries:
            matched = [kw for kw in entry.keywords if kw in normalized]
            if matched:
                return Classification(label=entry.label, matched_keywords=matched)
        if normalized.endswith(_QUESTION_ENDINGS):
            return Classification(label=Label.PROBE)
        return Classification(label=Label.OTHER)
