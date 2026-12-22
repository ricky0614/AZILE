"""入力理解: ユーザ（聞き手）の発話をラベルに分類する。

ルールはキーワード辞書（data/keywords.yaml）に従う。
判定の流れ（詳しくは docs/classification_rules.md）:

1. 発話を正規化する（全角/半角の統一、カタカナ→ひらがな）
2. janome で形態素解析し、各単語を原形にした文字列も作る（「つらくて」→「つらいて」）
3. 各ラベルのキーワードを、元の文字列と原形の文字列の両方で探す
   - exclude に当たる発話では、そのラベルは判定しない
   - キーワードの後ろに否定（「じゃない」など）が続く場合は negated_label として数える
   - weak_keywords（「んですね」など）だけに当たり、文に具体的な内容がなければ数えない
     （「そうなんですね」「大変なんですね」は言い換えにしない）
4. 当たったラベルのうち priority が最も小さいものを採用する
5. どれにも当たらなければ文末で判定する
   - あいづち（fallback_exclude。「そうですか」「なるほど」など）は other
   - 文末が「？」、または fallback_endings（「〜ですか」「〜ましたか」など）なら probe
   - それ以外は other
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from janome.tokenizer import Tokenizer

from azile.knowledge import KeywordEntry
from azile.models import Classification, ClassifiedSegment, Label

_QUESTION_ENDINGS = ("?",)  # 正規化で「？」も「?」になる
_CLAUSE_ENDS = "。!?、,."
_PUNCTUATION = "。!?、,.…~ー\\s" + "「『（【“‘" + "」』）】”’\"'()"
_SENTENCE_ENDINGS = ".!?。！？"
_CLOSING_QUOTES = "」』）】”’\"'"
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


def strip_closing_quotes(text: str) -> str:
    """文末の閉じ括弧・引用符を取り除く。"""
    return text.rstrip(_CLOSING_QUOTES)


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


def split_sentences(text: str) -> list[str]:
    """文末記号で発話を分け、閉じ括弧は直前の文に残す。"""
    parts = []
    start = 0
    index = 0
    while index < len(text):
        if text[index] in _SENTENCE_ENDINGS or text[index] in "\r\n":
            end = index + 1
            while end < len(text) and text[end] in _SENTENCE_ENDINGS:
                end += 1
            while end < len(text) and text[end] in _CLOSING_QUOTES:
                end += 1
            part = text[start:end].strip()
            if part:
                parts.append(part)
            start = end
            index = end
        else:
            index += 1
    remainder = text[start:].strip()
    if remainder:
        parts.append(remainder)
    return parts or [text.strip()]


def _is_phrase(text: str, phrase: str) -> bool:
    """text がその言い回しだけでできているか（「なるほど、そうですか」も可）を調べる。"""
    return text == phrase or text.endswith(("、" + phrase, "," + phrase))


def _has_only(text: str, words: list[str]) -> bool:
    """text が words と記号だけでできているか（ほかに具体的な内容がないか）を調べる。"""
    choices = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.fullmatch(f"(?:{choices}|[{_PUNCTUATION}])+", text) is not None


def _is_negated(
    text: str, keyword: str, negations: list[str], negations_right_after: list[str]
) -> bool:
    """text の中の keyword がすべて否定されているかを調べる。

    - negations: キーワードの後ろから文の区切り（。、？ など）までにあれば否定
      （「気にしすぎ**なんかじゃない**」）
    - negations_right_after: キーワードのすぐ後ろにあれば否定
      （「つらく**ない**でしょ」「大変**じゃない**よ」。「つらいのは無理もない」は否定にしない）

    ただしその文が「？」や「〜ですか」「〜の」で終わる場合は
    「気にしすぎじゃない？」「つらくないですか？」のような問いかけ・反語なので否定にしない。
    """
    start = text.find(keyword)
    if start < 0:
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
        negated = any(neg in clause_rest for neg in negations) or clause_rest.startswith(
            tuple(negations_right_after)
        )
        if not negated or is_question:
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
                negations_right_after=[normalize(n) for n in e.negations_right_after],
                negated_label=e.negated_label,
                exclude=[normalize(x) for x in e.exclude],
                fallback_endings=[normalize(x) for x in e.fallback_endings],
                fallback_exclude=[normalize(x) for x in e.fallback_exclude],
                weak_keywords=[normalize(x) for x in e.weak_keywords],
                filler_words=[normalize(x) for x in e.filler_words],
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
                # 元の文で見つかればその文で、原形でだけ見つかれば原形の文字列で否定を調べる
                # （janome は「疲れてない」を「疲れるてるない」のように崩すため）
                target = normalized if kw in normalized else base
                if (entry.negations or entry.negations_right_after) and _is_negated(
                    target, kw, entry.negations, entry.negations_right_after
                ):
                    if entry.negated_label is None:
                        continue
                    label = entry.negated_label
                hits.setdefault(label, []).append(kw)
        for entry in self._entries:
            found = hits.get(entry.label, [])
            if not found or not set(found) <= set(entry.weak_keywords):
                continue
            others = [kw for label, kws in hits.items() if label != entry.label for kw in kws]
            words = entry.weak_keywords + entry.filler_words + others
            if _has_only(normalized, words) or _has_only(base, words):
                del hits[entry.label]
        return hits

    def _classify_segment(self, text: str) -> ClassifiedSegment:
        hits = self.find_labels(text)
        if hits:
            label = min(hits, key=lambda lbl: self._priority.get(lbl, len(self._priority) + 1))
            matched_labels = sorted(
                hits,
                key=lambda lbl: self._priority.get(lbl, len(self._priority) + 1),
            )
            return ClassifiedSegment(
                text=text,
                label=label,
                matched_keywords=hits[label],
                matched_labels=matched_labels,
            )
        label = self._label_by_ending(text)
        return ClassifiedSegment(text=text, label=label, matched_labels=[label])

    def _label_by_ending(self, text: str) -> Label:
        """キーワードに当たらなかった文を、文末の形で判定する。

        「普段は二人で帰っていたのですか。」のように「？」がない質問も probe にする。
        ただし「そうですか。」「そうなんですか？」のようなあいづちは other にする。
        """
        core = strip_closing_quotes(normalize(text))
        bare = core.rstrip(_SENTENCE_ENDINGS + "…")
        for entry in self._entries:
            if any(_is_phrase(bare, x) for x in entry.fallback_exclude):
                return Label.OTHER
        for entry in self._entries:
            if entry.fallback_endings and bare.endswith(tuple(entry.fallback_endings)):
                return entry.label
        if core.endswith(_QUESTION_ENDINGS):
            return Label.PROBE
        return Label.OTHER

    def classify(self, text: str) -> Classification:
        """発話全体の要約分類と、順序を保った文単位の分類を返す。"""
        segments = [self._classify_segment(part) for part in split_sentences(text)]
        matched_labels = sorted(
            {label for segment in segments for label in segment.matched_labels},
            key=lambda lbl: self._priority.get(lbl, len(self._priority) + 1),
        )
        label = min(
            matched_labels, key=lambda lbl: self._priority.get(lbl, len(self._priority) + 1)
        )
        matched_keywords = [
            keyword
            for segment in segments
            if segment.label == label
            for keyword in segment.matched_keywords
        ]
        return Classification(
            label=label,
            matched_keywords=matched_keywords,
            matched_labels=matched_labels,
            segments=segments,
        )
