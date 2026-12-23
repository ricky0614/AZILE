from pathlib import Path

import pytest
import yaml

from azile.classifier import Classifier
from azile.knowledge import load_keywords
from azile.models import Label

CASES = yaml.safe_load((Path(__file__).parent / "cases" / "classification.yaml").read_text("utf-8"))


@pytest.fixture(scope="module")
def classifier():
    return Classifier(load_keywords())


@pytest.mark.parametrize("case", CASES, ids=[c["text"] for c in CASES])
def test_classification_cases(classifier, case):
    assert classifier.classify(case["text"]).label == Label(case["label"])


def test_priority_criticism_over_empathy(classifier):
    # 「大変」(共感) と「気にしすぎ」(否定) を両方含む場合は否定を優先
    assert classifier.classify("大変だろうけど気にしすぎだよ").label == Label.CRITICISM


def test_negated_criticism_becomes_empathy(classifier):
    # 否定された批判語は negated_label（共感）として数える
    result = classifier.classify("あなたのせいじゃないですよ")
    assert result.label == Label.EMPATHY
    assert result.matched_keywords == ["あなたのせい"]


def test_find_labels_returns_all_hits(classifier):
    # 複数のラベルに当たる場合は、当たったものをすべて確認できる
    hits = classifier.find_labels("大変だろうけど気にしすぎだよ")
    assert set(hits) == {Label.CRITICISM, Label.EMPATHY}


def test_classification_keeps_all_labels_for_evaluation(classifier):
    result = classifier.classify("つらかったですね。どうして休めなかったんですか？")
    assert result.label == Label.PROBE
    assert result.matched_labels == [Label.PROBE, Label.EMPATHY]
    assert [segment.label for segment in result.segments] == [Label.EMPATHY, Label.PROBE]
    assert [segment.text for segment in result.segments] == [
        "つらかったですね。",
        "どうして休めなかったんですか？",
    ]


def test_base_form_matching(classifier):
    # 「苦しく」は辞書にないが、原形「苦しい」で当たる
    assert classifier.classify("苦しくなりますよね").matched_keywords == ["苦しい"]


@pytest.mark.parametrize("text", ["それは？』", 'それは?"', "「それは？」"])
def test_question_without_keywords_stays_probe_when_quoted(classifier, text):
    result = classifier.classify(text)
    assert result.label == Label.PROBE
    assert result.segments[0].label == Label.PROBE


def test_question_ending_without_question_mark_is_probe(classifier):
    # キーワードがなくても「〜のですか。」で終わる文は掘り下げ質問
    result = classifier.classify("それともみんなで帰っていたのですか。")
    assert result.label == Label.PROBE
    assert result.segments[0].label == Label.PROBE


def test_backchannel_is_not_question_in_multi_sentence(classifier):
    # 「そうですか。」はあいづち、次の文の質問だけが掘り下げ質問になる
    result = classifier.classify("そうですか。いつからですか？")
    assert [s.label for s in result.segments] == [Label.OTHER, Label.PROBE]
    assert result.label == Label.PROBE


@pytest.mark.parametrize(
    "text",
    [
        "大変なんですね。",
        "不安なんですね。",
        "それはとても大変だったんですね。",
        "疲れているんですね。",
        "悔しかったんですね。",
        "そうだったんですね。",
    ],
)
def test_feeling_only_sentence_is_not_paraphrase(classifier, text):
    # 気持ちの言葉だけの文は共感だけに数え、言い換えには数えない
    assert classifier.classify(text).matched_labels == [Label.EMPATHY]


@pytest.mark.parametrize(
    "text", ["断れないのがしんどいんですね。", "毎日遅くまで働いていて、大変なんですね。"]
)
def test_feeling_with_content_keeps_paraphrase(classifier, text):
    # 話の内容も言い直していれば、共感と言い換えの両方に数える
    assert classifier.classify(text).matched_labels == [Label.EMPATHY, Label.PARAPHRASE]
