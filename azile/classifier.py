"""入力理解: ユーザ（聞き手）の発話をラベルに分類する。

ルールはキーワード辞書（data/keywords.yaml）に従う。
判定の流れ（詳しくは docs/classification_rules.md）:

1. 発話を正規化する（全角/半角の統一、カタカナ→ひらがな）
2. janome で形態素解析し、各単語を原形にした文字列も作る（「つらくて」→「つらいて」）
3. 各ラベルのキーワードを、元の文字列と原形の文字列の両方で探す
   - exclude に当たる発話では、そのラベルは判定しない
   - キーワードの後ろに否定（「じゃない」など）が続く場合は negated_label として数える
4. 当たったラベルのうち priority が最も小さいものを採用する
5. どれにも当たらなければ、文末が「？」なら probe、それ以外は other
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

from janome.tokenizer import Tokenizer

from azile.knowledge import KeywordEntry
from azile.models import Classification, Label

_QUESTION_ENDINGS = ("?",)  # 正規化で「？」も「?」になる
_CLAUSE_ENDS = "。!?、,."
# 「甘えじゃないですか」「気にしすぎじゃないの」のような反語（＝批判）の文末
_RHETORICAL_ENDINGS = ("か", "の", "かな", "かね")


def _katakana_to_hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def normalize(text: str) -> str:
    """比較用に発話を正規化する。

    - 全角英数・記号を半角に、半角カナを全角にそろえる（NFKC）
    - カタカナをひらがなにそろえる（「ツラい」→「つらい」）
    - 前後の空白を除く
    """
    text = unicodedata.normalize("NFKC", text)
    return _katakana_to_hiragana(text).strip()


@lru_cache(maxsize=1)
def _tokenizer() -> Tokenizer:
    # 辞書の読み込みに時間がかかるので 1 回だけ作る
    return Tokenizer()


def to_base_form(text: str) -> str:
    """各単語を原形にしてつなげた文字列を返す（例:「つらくて」→「つらいて」）。"""
    parts = []
    for token in _tokenizer().tokenize(text):
        base = token.base_form
        parts.append(token.surface if base == "*" else base)
    return "".join(parts)


def _is_negated(text: str, keyword: str, negations: list[str]) -> bool:
    """text の中の keyword がすべて否定されているかを調べる。

    キーワードの後ろから文の区切り（。、？ など）までに否定表現があれば否定とみなす。
    ただしその文が「？」や「〜ですか」「〜の」で終わる場合は
    「気にしすぎじゃない？」「甘えじゃないですか」のような反語（＝批判）なので否定にしない。
    """
    start = text.find(keyword)
    if start < 0:
        # 原形の文字列でだけ当たった場合は否定の判定をしない
        return False
    while start >= 0:
        rest_start = start + len(keyword)
        end = rest_start
        while end < len(text) and text[end] not in _CLAUSE_ENDS:
            end += 1
        clause_rest = text[rest_start:end]
        is_question = (end < len(text) and text[end] == "?") or clause_rest.endswith(
            _RHETORICAL_ENDINGS
        )
        if not any(neg in clause_rest for neg in negations) or is_question:
            return False
        start = text.find(keyword, rest_start)
    return True


class Classifier:
    def __init__(self, keywords: list[KeywordEntry]):
        # priority の昇順に並んでいる前提
        self._entries = [
            KeywordEntry(
                label=e.label,
                priority=e.priority,
                keywords=[normalize(k) for k in e.keywords],
                negations=[normalize(n) for n in e.negations],
                negated_label=e.negated_label,
                exclude=[normalize(x) for x in e.exclude],
            )
            for e in keywords
        ]
        self._priority = {e.label: e.priority for e in self._entries}

    def find_labels(self, text: str) -> dict[Label, list[str]]:
        """当たったラベルと、そのキーワードをすべて返す（複数ラベルの確認用）。"""
        normalized = normalize(text)
        base = to_base_form(normalized)
        hits: dict[Label, list[str]] = {}
        for entry in self._entries:
            if any(x in normalized for x in entry.exclude):
                continue
            for kw in entry.keywords:
                if kw not in normalized and kw not in base:
                    continue
                label = entry.label
                if entry.negations and _is_negated(normalized, kw, entry.negations):
                    if entry.negated_label is None:
                        continue
                    label = entry.negated_label
                hits.setdefault(label, []).append(kw)
        return hits

    def classify(self, text: str) -> Classification:
        hits = self.find_labels(text)
        if hits:
            label = min(hits, key=lambda lbl: self._priority.get(lbl, len(self._priority) + 1))
            return Classification(label=label, matched_keywords=hits[label])
        if normalize(text).endswith(_QUESTION_ENDINGS):
            return Classification(label=Label.PROBE)
        return Classification(label=Label.OTHER)
