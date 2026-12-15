import pytest

from azile.dialogue import DialogueManager
from azile.knowledge import load_dialogue_rules
from azile.models import Classification, ClassifiedSegment, ConsultantState, Label, Stage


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


# --- 段階の境界値（dialogue_rules.yaml の stages） ---


@pytest.mark.parametrize(
    "trust, emotion, expected",
    [
        # 反発: 信頼度 15 未満
        (14, 0, Stage.RESISTANT),
        (15, 0, Stage.GUARDED),
        # 反発: 感情 -60 未満
        (40, -61, Stage.RESISTANT),
        (40, -60, Stage.GUARDED),
        # 打ち明け始め: 信頼度 50 以上
        (49, 0, Stage.GUARDED),
        (50, 0, Stage.OPENING_UP),
        # 本音: 信頼度 75 以上かつ感情 20 以上
        (74, 20, Stage.OPENING_UP),
        (75, 20, Stage.HONEST),
        (75, 19, Stage.OPENING_UP),
        # 反発は本音より先に判定する
        (90, -61, Stage.RESISTANT),
    ],
)
def test_stage_boundaries(dialogue, trust, emotion, expected):
    assert dialogue.decide_stage(trust, emotion) == expected


# --- ラベルごとの効果（dialogue_rules.yaml の effects） ---


@pytest.mark.parametrize(
    "label, d_trust, d_emotion",
    [
        (Label.EMPATHY, 10, 10),
        (Label.PARAPHRASE, 8, 5),
        (Label.PROBE, 5, 0),
        (Label.ADVICE, 0, 0),  # 信頼度 60 以上なら早すぎる助言にならない
        (Label.CRITICISM, -20, -25),
        (Label.OTHER, -2, 0),
    ],
)
def test_effect_of_each_label(dialogue, label, d_trust, d_emotion):
    before = ConsultantState(trust=60, emotion=0, stage=Stage.OPENING_UP)
    after = dialogue.next_segment_state(before, Classification(label=label))
    assert (after.trust - before.trust, after.emotion - before.emotion) == (d_trust, d_emotion)


def test_early_advice_adds_penalty_to_advice_effect(dialogue):
    before = ConsultantState(trust=59, emotion=0)
    after = dialogue.next_segment_state(before, Classification(label=Label.ADVICE))
    assert (after.trust, after.emotion) == (49, -10)


def test_segment_state_changes_stage_but_not_turn(dialogue):
    before = ConsultantState(trust=45, emotion=0, stage=Stage.GUARDED, turn=3)
    after = dialogue.next_segment_state(before, Classification(label=Label.EMPATHY))
    assert after.stage == Stage.OPENING_UP
    assert after.turn == 3


def test_next_state_advances_turn_by_one(dialogue):
    before = ConsultantState(turn=3)
    after = dialogue.next_state(before, Classification(label=Label.PROBE))
    assert after.turn == 4


# --- 複数文の発言 ---


def _two_sentences(first: Label, second: Label) -> Classification:
    return Classification(
        label=first,
        matched_labels=[first, second],
        segments=[
            ClassifiedSegment(text="1文目。", label=first, matched_labels=[first]),
            ClassifiedSegment(text="2文目。", label=second, matched_labels=[second]),
        ],
    )


@pytest.mark.parametrize(
    "first, second, expected_trust, expected_emotion",
    [
        # 共感で信頼度 65 になってから助言 → 早すぎる助言にならない
        (Label.EMPATHY, Label.ADVICE, 65, 10),
        # 信頼度 55 のまま助言 → 早すぎる助言（-10）になってから共感
        (Label.ADVICE, Label.EMPATHY, 55, 0),
    ],
)
def test_multi_sentence_turn_applies_sentences_in_order(
    dialogue, first, second, expected_trust, expected_emotion
):
    before = ConsultantState(trust=55, emotion=0, stage=Stage.OPENING_UP, turn=2)
    after = dialogue.next_state(before, _two_sentences(first, second))
    assert (after.trust, after.emotion) == (expected_trust, expected_emotion)
    assert after.turn == 3


def test_multi_sentence_turn_clamps_after_each_sentence(dialogue):
    # 1文ごとに範囲内へ収めるため、順番によって結果が変わる
    before = ConsultantState(trust=95, emotion=0, stage=Stage.OPENING_UP)
    empathy_first = dialogue.next_state(before, _two_sentences(Label.EMPATHY, Label.CRITICISM))
    criticism_first = dialogue.next_state(before, _two_sentences(Label.CRITICISM, Label.EMPATHY))
    assert empathy_first.trust == 80  # 95 → 100（上限）→ 80
    assert criticism_first.trust == 85  # 95 → 75 → 85


def test_resistant_stage_is_left_when_trust_recovers(dialogue):
    before = ConsultantState(trust=10, emotion=0, stage=Stage.RESISTANT)
    after = dialogue.next_state(before, Classification(label=Label.EMPATHY))
    assert after.trust == 20
    assert after.stage == Stage.GUARDED


# --- 「その他」の減点は1回の発言につき最大1回（#47） ---


def _turn(*labels: Label) -> Classification:
    return Classification(
        label=labels[0],
        matched_labels=list(dict.fromkeys(labels)),
        segments=[
            ClassifiedSegment(text=f"{i + 1}文目。", label=label, matched_labels=[label])
            for i, label in enumerate(labels)
        ],
    )


@pytest.mark.parametrize(
    "labels, expected_trust",
    [
        ((Label.OTHER,), 28),  # 1文: これまでどおり -2
        ((Label.OTHER, Label.OTHER), 28),  # 全部その他: 1回だけ -2
        ((Label.OTHER, Label.OTHER, Label.OTHER), 28),
        ((Label.OTHER, Label.EMPATHY), 40),  # 混ざった発言: その他は減点しない
        ((Label.EMPATHY, Label.OTHER), 40),
        ((Label.OTHER, Label.PARAPHRASE), 38),
    ],
)
def test_other_penalty_is_applied_at_most_once_per_turn(dialogue, labels, expected_trust):
    after = dialogue.next_state(ConsultantState(trust=30), _turn(*labels))
    assert after.trust == expected_trust
    assert after.turn == 1


def test_repeated_two_sentence_backchannels_do_not_make_consultant_resistant(dialogue):
    state = dialogue.initial_state()
    for _ in range(4):
        state = dialogue.next_state(state, _turn(Label.OTHER, Label.OTHER))
    assert state.trust == 22
    assert state.stage == Stage.GUARDED


def test_segment_states_returns_state_after_each_sentence(dialogue):
    before = ConsultantState(trust=30, emotion=0)
    states = dialogue.segment_states(before, _turn(Label.EMPATHY, Label.OTHER, Label.PROBE))
    assert [s.trust for s in states] == [40, 40, 45]
    # ターン数は進めない（next_state が最後に1つ進める）
    assert all(s.turn == before.turn for s in states)


def test_segment_states_penalizes_only_the_last_sentence_of_an_all_other_turn(dialogue):
    states = dialogue.segment_states(ConsultantState(trust=30), _turn(Label.OTHER, Label.OTHER))
    assert [s.trust for s in states] == [30, 28]


def test_segment_states_without_segments_treats_turn_as_one_sentence(dialogue):
    states = dialogue.segment_states(ConsultantState(trust=30), Classification(label=Label.OTHER))
    assert [s.trust for s in states] == [28]
