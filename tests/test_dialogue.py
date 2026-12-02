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


# --- 対話履歴ルール（docs/dialogue-history-design.md） ---


def _run(dialogue, labels, state=None):
    state = state or dialogue.initial_state()
    for label in labels:
        state = dialogue.next_state(state, Classification(label=label))
    return state


def test_recent_labels_keep_only_window(dialogue):
    window = dialogue.rules.history.window
    labels = [Label.EMPATHY, Label.PROBE, Label.PARAPHRASE, Label.OTHER, Label.PROBE]
    state = _run(dialogue, labels)
    assert state.recent_labels == tuple(labels[-window:])


def test_repeated_empathy_loses_effect_from_third_time(dialogue):
    start = dialogue.initial_state()
    gains = []
    state = start
    for _ in range(4):
        after = dialogue.next_state(state, Classification(label=Label.EMPATHY))
        gains.append(after.trust - state.trust)
        state = after
    assert gains == [10, 10, 5, 0]


def test_switching_label_resets_repetition(dialogue):
    state = _run(dialogue, [Label.EMPATHY, Label.EMPATHY, Label.PARAPHRASE])
    after = dialogue.next_state(state, Classification(label=Label.EMPATHY))
    assert after.trust - state.trust == 10


def test_probe_after_empathy_gets_follow_up_bonus(dialogue):
    state = _run(dialogue, [Label.EMPATHY])
    after = dialogue.next_state(state, Classification(label=Label.PROBE))
    assert (after.trust - state.trust, after.emotion - state.emotion) == (8, 3)


def test_probe_without_acceptance_has_no_bonus(dialogue):
    state = _run(dialogue, [Label.OTHER])
    after = dialogue.next_state(state, Classification(label=Label.PROBE))
    assert (after.trust - state.trust, after.emotion - state.emotion) == (5, 0)


def test_probe_streak_lowers_emotion(dialogue):
    state = _run(dialogue, [Label.PROBE, Label.PROBE])
    assert state.emotion == 0
    after = dialogue.next_state(state, Classification(label=Label.PROBE))
    assert after.emotion == -5
    assert after.trust - state.trust == 2  # 3回連続なので効果は50%


def test_resistant_needs_consecutive_acceptance_to_recover(dialogue):
    state = _run(dialogue, [Label.CRITICISM])
    assert state.stage == Stage.RESISTANT
    # 信頼度は 15 まで戻るが、受容的な応答が続いていないので反発のまま
    state = dialogue.next_state(state, Classification(label=Label.PROBE))
    assert state.trust == 15
    assert state.stage == Stage.RESISTANT
    state = dialogue.next_state(state, Classification(label=Label.EMPATHY))
    assert state.stage == Stage.RESISTANT
    state = dialogue.next_state(state, Classification(label=Label.EMPATHY))
    assert state.stage == Stage.GUARDED


def test_recent_criticism_blocks_honest(dialogue):
    state = ConsultantState(trust=90, emotion=60, stage=Stage.HONEST, recent_labels=())
    state = dialogue.next_state(state, Classification(label=Label.CRITICISM))
    state = dialogue.next_state(state, Classification(label=Label.EMPATHY))
    # 数値上は本音の条件（信頼度75・感情20以上）を満たすが、直近に批判がある
    assert (state.trust, state.emotion) == (80, 45)
    assert state.stage == Stage.OPENING_UP
    state = _run(dialogue, [Label.PARAPHRASE, Label.PROBE], state)
    assert Label.CRITICISM not in state.recent_labels
    assert state.stage == Stage.HONEST


def test_rules_without_history_section_disable_history(tmp_path):
    import yaml

    from azile.knowledge import DATA_DIR

    raw = yaml.safe_load((DATA_DIR / "dialogue_rules.yaml").read_text(encoding="utf-8"))
    del raw["history"]
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    plain = DialogueManager(load_dialogue_rules(path))
    state = _run(plain, [Label.EMPATHY] * 4)
    assert state.trust == 70
    assert state.recent_labels == ()
