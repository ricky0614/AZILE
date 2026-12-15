import pytest

from azile.dialogue import DialogueManager
from azile.knowledge import load_dialogue_rules
from azile.models import Classification, ConsultantState, Label, Stage


@pytest.fixture
def dialogue():
    return DialogueManager(load_dialogue_rules())


def test_stage_uses_trust_and_emotion(dialogue):
    assert dialogue.decide_stage(10, 0) == Stage.RESISTANT
    assert dialogue.decide_stage(70, -61) == Stage.RESISTANT
    assert dialogue.decide_stage(80, 0) == Stage.OPENING_UP
    assert dialogue.decide_stage(80, 20) == Stage.HONEST
    assert dialogue.decide_stage(45, 30) == Stage.GUARDED


def test_strong_negative_emotion_can_trigger_resistance(dialogue):
    before = ConsultantState(trust=40, emotion=-50, stage=Stage.GUARDED)
    after = dialogue.next_state(before, Classification(label=Label.CRITICISM))
    assert after.trust == 20
    assert after.emotion == -75
    assert after.stage == Stage.RESISTANT


def test_state_values_are_clamped(dialogue):
    positive = ConsultantState(trust=95, emotion=95, stage=Stage.HONEST)
    after_positive = dialogue.next_state(positive, Classification(label=Label.EMPATHY))
    assert (after_positive.trust, after_positive.emotion) == (100, 100)

    negative = ConsultantState(trust=5, emotion=-90, stage=Stage.RESISTANT)
    after_negative = dialogue.next_state(negative, Classification(label=Label.CRITICISM))
    assert (after_negative.trust, after_negative.emotion) == (0, -100)


def test_early_advice_uses_state_before_the_turn(dialogue):
    classification = Classification(label=Label.ADVICE)
    assert dialogue.is_early_advice(classification, ConsultantState(trust=59))
    assert not dialogue.is_early_advice(classification, ConsultantState(trust=60))


def test_positive_secondary_label_does_not_offset_mixed_early_advice(dialogue):
    classification = Classification(
        label=Label.ADVICE,
        matched_labels=[Label.ADVICE, Label.EMPATHY],
    )
    after = dialogue.next_state(ConsultantState(trust=30), classification)

    assert (after.trust, after.emotion) == (20, -10)


def test_positive_secondary_label_adds_listening_bonus_when_no_harmful_label(dialogue):
    classification = Classification(
        label=Label.PROBE,
        matched_labels=[Label.PROBE, Label.EMPATHY],
    )
    after = dialogue.next_state(ConsultantState(trust=30), classification)

    assert (after.trust, after.emotion) == (39, 4)
