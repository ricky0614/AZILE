from azile.evaluator import Evaluator
from azile.knowledge import load_evaluation_rules
from azile.models import Classification, ConsultantState, Label, Stage, Turn


def make_turn(
    index: int,
    label: Label,
    matched_labels: list[Label] | None = None,
    trust: int = 30,
) -> Turn:
    state = ConsultantState(trust=trust, stage=Stage.GUARDED, turn=index)
    return Turn(
        index=index,
        user_text="例文",
        classification=Classification(
            label=label,
            matched_labels=matched_labels or [label],
        ),
        reply="返答",
        state_before=state,
        state_after=state,
    )


def make_evaluator() -> Evaluator:
    return Evaluator(
        load_evaluation_rules(),
        is_early_advice=lambda turn: (
            turn.classification.label == Label.ADVICE and turn.state_before.trust < 60
        ),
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


def test_early_advice_penalty_has_turn_specific_feedback():
    result = make_evaluator().evaluate([make_turn(0, Label.ADVICE, trust=30)])
    scores = {category.key: category.score for category in result.categories}
    assert scores["advice_timing"] == 10
    assert any(
        feedback.kind == "improve" and feedback.turn_index == 0 and "1回目" in feedback.message
        for feedback in result.feedback
    )
