from pathlib import Path

import pytest
import yaml

from azile.evaluator import Evaluator
from azile.knowledge import load_all_scenarios, load_evaluation_rules
from azile.models import Classification, ClassifiedSegment, ConsultantState, Label, Stage, Turn
from azile.session import Knowledge, Session

SCRIPTED_CASES = yaml.safe_load(
    (Path(__file__).parent / "cases" / "evaluation_dialogues.yaml").read_text("utf-8")
)


def make_turn(
    index: int,
    label: Label,
    matched_labels: list[Label] | None = None,
    trust: int = 30,
    segments: list[ClassifiedSegment] | None = None,
) -> Turn:
    state = ConsultantState(trust=trust, stage=Stage.GUARDED, turn=index)
    return Turn(
        index=index,
        user_text="例文",
        classification=Classification(
            label=label,
            matched_labels=matched_labels or [label],
            segments=segments or [],
        ),
        reply="返答",
        state_before=state,
        state_after=state,
    )


def make_evaluator() -> Evaluator:
    return Evaluator(
        load_evaluation_rules(),
        is_early_advice=lambda turn: [
            labels == Label.ADVICE and turn.state_before.trust < 60
            for labels in (
                [segment.label for segment in turn.classification.segments]
                or [turn.classification.label]
            )
        ],
    )


def test_empty_dialogue_has_zero_score():
    result = make_evaluator().evaluate([])
    assert result.total == 0
    assert result.max_total == 100
    assert all(category.score == 0 for category in result.categories)


def test_multiple_labels_contribute_to_each_relevant_category():
    turn = make_turn(0, Label.PROBE, [Label.PROBE, Label.EMPATHY])
    result = make_evaluator().evaluate([turn])
    scores = {category.key: category.score for category in result.categories}
    assert scores["empathy"] == 20
    assert scores["probe"] == 20
    evidence = {(feedback.kind, feedback.turn_index) for feedback in result.feedback}
    assert ("good", 0) in evidence


def test_ratio_scores_use_sentence_segments_as_the_denominator():
    segments = [
        ClassifiedSegment("質問", Label.PROBE, matched_labels=[Label.PROBE]),
        *[ClassifiedSegment("相づち", Label.OTHER, matched_labels=[Label.OTHER]) for _ in range(4)],
    ]
    result = make_evaluator().evaluate(
        [make_turn(0, Label.PROBE, matched_labels=[Label.PROBE, Label.OTHER], segments=segments)]
    )
    scores = {category.key: category.score for category in result.categories}
    assert scores["probe"] == 16


def test_penalties_count_each_sentence_but_feedback_is_attached_once_per_turn():
    segments = [
        ClassifiedSegment("助言1", Label.ADVICE, matched_labels=[Label.ADVICE]),
        ClassifiedSegment("助言2", Label.ADVICE, matched_labels=[Label.ADVICE]),
        ClassifiedSegment("批判1", Label.CRITICISM, matched_labels=[Label.CRITICISM]),
        ClassifiedSegment("批判2", Label.CRITICISM, matched_labels=[Label.CRITICISM]),
    ]
    turn = make_turn(
        0,
        Label.ADVICE,
        matched_labels=[Label.ADVICE, Label.CRITICISM],
        segments=segments,
    )
    result = make_evaluator().evaluate([turn])
    scores = {category.key: category.score for category in result.categories}
    assert scores["advice_timing"] == 0
    assert scores["no_criticism"] == 0
    early_advice_feedback = [
        item
        for item in result.feedback
        if item.turn_index == 0 and "信頼関係ができる前" in item.message
    ]
    criticism_feedback = [
        item for item in result.feedback if item.turn_index == 0 and "否定・批判" in item.message
    ]
    assert len(early_advice_feedback) == 1
    assert len(criticism_feedback) == 1


def test_early_advice_penalty_has_turn_specific_feedback():
    result = make_evaluator().evaluate([make_turn(0, Label.ADVICE, trust=30)])
    scores = {category.key: category.score for category in result.categories}
    assert scores["advice_timing"] == 10
    assert any(
        feedback.kind == "improve" and feedback.turn_index == 0 and "1回目" in feedback.message
        for feedback in result.feedback
    )


@pytest.mark.parametrize("case", SCRIPTED_CASES, ids=lambda case: case["id"])
def test_scripted_dialogues_match_rubric_and_feedback(case):
    scenario = next(s for s in load_all_scenarios() if s.id == case["scenario"])
    session = Session(scenario=scenario, knowledge=Knowledge.load_default())
    for utterance in case["turns"]:
        session.send(utterance)

    result = session.evaluate()
    actual_scores = {item.key: item.score for item in result.categories}
    feedback = [item.message for item in result.feedback]

    assert actual_scores == case["scores"]
    assert result.total == case["total"]
    for expected in case.get("feedback_contains", []):
        assert any(expected in message for message in feedback), expected


ADVICE_TIMING = next(c for c in load_evaluation_rules().categories if c.key == "advice_timing")


@pytest.mark.parametrize("label", [Label.EMPATHY, Label.PARAPHRASE, Label.PROBE])
def test_advice_timing_is_praised_when_the_user_listened(label):
    result = make_evaluator().evaluate([make_turn(0, label)])
    assert ADVICE_TIMING.good in [item.message for item in result.feedback]


@pytest.mark.parametrize("label", [Label.CRITICISM, Label.OTHER])
def test_advice_timing_is_not_praised_without_listening(label):
    result = make_evaluator().evaluate([make_turn(0, label)])
    scores = {category.key: category.score for category in result.categories}
    assert scores["advice_timing"] == 20  # 点数は変えず、ほめる文だけを出さない
    assert ADVICE_TIMING.good not in [item.message for item in result.feedback]


@pytest.mark.parametrize(("trust", "expected"), [(59, 10), (60, 20)])
def test_advice_is_penalized_only_below_the_trust_threshold(trust, expected):
    result = make_evaluator().evaluate([make_turn(0, Label.ADVICE, trust=trust)])
    scores = {category.key: category.score for category in result.categories}
    assert scores["advice_timing"] == expected


@pytest.mark.parametrize(("count", "expected"), [(0, 20), (1, 10), (2, 0), (3, 0)])
def test_criticism_penalty_never_goes_below_zero(count, expected):
    turns = [make_turn(i, Label.CRITICISM) for i in range(count)]
    result = make_evaluator().evaluate([*turns, make_turn(count, Label.OTHER)])
    scores = {category.key: category.score for category in result.categories}
    assert scores["no_criticism"] == expected


@pytest.mark.parametrize(
    ("probes", "others", "score", "kind"),
    [(1, 4, 16, "good"), (3, 13, 15, None), (1, 7, 10, None), (0, 4, 0, "improve")],
)
def test_category_feedback_thresholds(probes, others, score, kind):
    labels = [Label.PROBE] * probes + [Label.OTHER] * others
    result = make_evaluator().evaluate([make_turn(i, lbl) for i, lbl in enumerate(labels)])
    probe = next(c for c in load_evaluation_rules().categories if c.key == "probe")
    kinds = [item.kind for item in result.feedback if item.message in (probe.good, probe.improve)]
    assert next(c.score for c in result.categories if c.key == "probe") == score
    assert kinds == ([kind] if kind else [])


@pytest.mark.parametrize("key", ["early_advice", "criticism"])
def test_turn_feedback_suggests_a_next_action(key):
    assert load_evaluation_rules().turn_feedback[key].endswith("ましょう。")
