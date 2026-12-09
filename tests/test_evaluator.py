"""評価（採点・フィードバック）のテスト。

data/evaluation_rules.yaml の現在の値（各項目 20 点・5 項目・good_at 0.8・improve_below 0.5）で
採点の境界とフィードバックを固定する。評価基準を変えた場合はこのテストの期待値も見直すこと。
"""

import pytest

from azile.dialogue import DialogueManager
from azile.evaluator import Evaluator
from azile.knowledge import load_all_scenarios, load_dialogue_rules, load_evaluation_rules
from azile.models import Classification, ConsultantState, Label, Stage, Turn
from azile.session import Knowledge, Session

RULES = load_evaluation_rules()
DIALOGUE = DialogueManager(load_dialogue_rules())
EARLY_ADVICE_TRUST = DIALOGUE.rules.early_advice_trust_below  # 60

E, PA, PR, A, C, OT = (
    Label.EMPATHY,
    Label.PARAPHRASE,
    Label.PROBE,
    Label.ADVICE,
    Label.CRITICISM,
    Label.OTHER,
)


def make_turns(labels, trust=30, stages=None):
    """ラベル列から Turn 列を作る。trust は発話前の信頼度（全発話共通）。"""
    stages = stages or [Stage.GUARDED] * len(labels)
    turns = []
    for i, (label, stage) in enumerate(zip(labels, stages, strict=True)):
        before = ConsultantState(trust=trust, turn=i)
        after = ConsultantState(trust=trust, stage=stage, turn=i + 1)
        turns.append(Turn(i, f"発話{i}", Classification(label), "返答", before, after))
    return turns


@pytest.fixture
def evaluator():
    return Evaluator(
        RULES, is_early_advice=lambda t: DIALOGUE.is_early_advice(t.classification, t.state_before)
    )


def scores(result):
    return {c.key: c.score for c in result.categories}


def turn_feedback(result, kind="improve"):
    return [f for f in result.feedback if f.turn_index is not None and f.kind == kind]


# ---------------------------------------------------------------- 前提


def test_rules_assumed_by_these_tests():
    assert [c.key for c in RULES.categories] == [
        "empathy",
        "paraphrase",
        "probe",
        "advice_timing",
        "no_criticism",
    ]
    assert all(c.max_score == 20 for c in RULES.categories)
    assert (RULES.good_at, RULES.improve_below) == (0.8, 0.5)


# ---------------------------------------------------------------- 空の対話


def test_empty_dialogue(evaluator):
    result = evaluator.evaluate([])
    # 発話がなければ、減点方式の項目も含めて全項目 0 点
    assert all(c.score == 0 for c in result.categories)
    assert result.total == 0
    assert result.max_total == 100
    assert not any(f.kind == "good" for f in result.feedback)
    assert [f for f in result.feedback if f.turn_index is not None] == []


def test_empty_dialogue_does_not_claim_advice_or_criticism(evaluator):
    # 発話がないのに「助言が早い」「批判があった」と指摘しない。割合の項目は改善を促す
    messages = {f.message for f in evaluator.evaluate([]).feedback}
    for rule in RULES.categories:
        if rule.type == "penalty":
            assert rule.improve not in messages
        else:
            assert rule.improve in messages


# ---------------------------------------------------------------- 割合で採点する項目


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        # empathy: full_ratio 0.3
        ([E] * 3 + [OT] * 7, 20),  # ちょうど 0.3 で満点
        ([E] * 2 + [OT] * 8, 13),  # 0.2 / 0.3 * 20 = 13.3 → 13
        ([E] * 1 + [OT] * 9, 7),  # 0.1 / 0.3 * 20 = 6.7 → 7
        ([E] * 10, 20),  # 割合が 1 でも上限 20 点
        ([OT] * 10, 0),
    ],
)
def test_empathy_ratio(evaluator, labels, expected):
    assert scores(evaluator.evaluate(make_turns(labels)))["empathy"] == expected


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        # paraphrase: full_ratio 0.2
        ([PA] * 2 + [OT] * 8, 20),
        ([PA] * 1 + [OT] * 9, 10),
        ([PA] * 1 + [OT] * 4, 20),
    ],
)
def test_paraphrase_ratio(evaluator, labels, expected):
    assert scores(evaluator.evaluate(make_turns(labels)))["paraphrase"] == expected


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        # probe: full_ratio 0.25
        ([PR] * 1 + [OT] * 3, 20),
        ([PR] * 1 + [OT] * 4, 16),  # 0.2 / 0.25 * 20 = 16
        ([PR] * 3 + [OT] * 13, 15),  # 0.1875 / 0.25 * 20 = 15
        ([PR] * 1 + [OT] * 7, 10),  # 0.125 / 0.25 * 20 = 10
    ],
)
def test_probe_ratio(evaluator, labels, expected):
    assert scores(evaluator.evaluate(make_turns(labels)))["probe"] == expected


# ---------------------------------------------------------------- 減点方式の項目


@pytest.mark.parametrize(("count", "expected"), [(0, 20), (1, 10), (2, 0), (3, 0)])
def test_early_advice_penalty(evaluator, count, expected):
    result = evaluator.evaluate(make_turns([A] * count + [OT]))
    assert scores(result)["advice_timing"] == expected


@pytest.mark.parametrize(
    ("trust", "expected"),
    [(EARLY_ADVICE_TRUST - 1, 10), (EARLY_ADVICE_TRUST, 20)],
)
def test_advice_is_penalized_only_before_trust_threshold(evaluator, trust, expected):
    result = evaluator.evaluate(make_turns([A], trust=trust))
    assert scores(result)["advice_timing"] == expected


@pytest.mark.parametrize(("count", "expected"), [(0, 20), (1, 10), (2, 0), (3, 0)])
def test_criticism_penalty(evaluator, count, expected):
    result = evaluator.evaluate(make_turns([C] * count + [OT]))
    assert scores(result)["no_criticism"] == expected


# ---------------------------------------------------------------- 合計点


def test_perfect_dialogue_gets_full_score(evaluator):
    # 共感 3/10, 言い換え 2/10, 質問 3/10 で全項目が満点の割合に届く。助言・批判なし
    labels = [E, PR, PA, E, PR, OT, E, PA, PR, OT]
    result = evaluator.evaluate(make_turns(labels))
    assert scores(result) == {c.key: 20 for c in RULES.categories}
    assert result.total == result.max_total == 100


@pytest.mark.parametrize(
    "labels",
    [
        [E] * 10,
        [E, PA, PR] * 5,
        [A, C] * 5,
        [C] * 10,
        [OT],
    ],
)
def test_scores_stay_within_bounds(evaluator, labels):
    result = evaluator.evaluate(make_turns(labels))
    for c in result.categories:
        assert 0 <= c.score <= c.max_score
    assert result.total == sum(c.score for c in result.categories)
    assert 0 <= result.total <= result.max_total


def test_worst_dialogue_gets_zero(evaluator):
    result = evaluator.evaluate(make_turns([A, C, A, C]))
    assert result.total == 0


# ---------------------------------------------------------------- 項目ごとのフィードバック


def category_feedback(result, key):
    rule = next(c for c in RULES.categories if c.key == key)
    kinds = [f.kind for f in result.feedback if f.message in (rule.good, rule.improve)]
    assert len(kinds) <= 1
    return kinds[0] if kinds else None


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        ([PR] * 1 + [OT] * 4, "good"),  # 16/20 = 0.8 → good
        ([PR] * 3 + [OT] * 13, None),  # 15/20 = 0.75 → どちらも出さない
        ([PR] * 1 + [OT] * 7, None),  # 10/20 = 0.5 → improve にはしない
        ([OT] * 10, "improve"),  # 0 点
    ],
)
def test_category_feedback_thresholds(evaluator, labels, expected):
    assert category_feedback(evaluator.evaluate(make_turns(labels)), "probe") == expected


def test_penalty_feedback_threshold(evaluator):
    # 1 回の批判で 10/20 = 0.5 → improve にはしない。2 回で 0 点 → improve
    assert category_feedback(evaluator.evaluate(make_turns([C, OT])), "no_criticism") is None
    assert category_feedback(evaluator.evaluate(make_turns([C, C])), "no_criticism") == "improve"


def test_category_feedback_is_not_tied_to_a_turn(evaluator):
    result = evaluator.evaluate(make_turns([A, C, OT]))
    messages = {c.good for c in RULES.categories} | {c.improve for c in RULES.categories}
    for f in result.feedback:
        if f.message in messages:
            assert f.turn_index is None


# ---------------------------------------------------------------- 発話ごとのフィードバック


def test_early_advice_feedback_points_to_the_turn(evaluator):
    result = evaluator.evaluate(make_turns([E, OT, A]))
    [fb] = turn_feedback(result)
    assert fb.kind == "improve"
    assert fb.turn_index == 2
    assert fb.message.startswith("3回目の発言：")
    assert "助言" in fb.message


def test_criticism_feedback_points_to_the_turn(evaluator):
    result = evaluator.evaluate(make_turns([C, E, OT, C]))
    fbs = turn_feedback(result)
    assert [f.turn_index for f in fbs] == [0, 3]
    assert [f.message.split("：")[0] for f in fbs] == ["1回目の発言", "4回目の発言"]
    assert all(f.kind == "improve" and "否定・批判" in f.message for f in fbs)


def test_advice_after_trust_is_built_has_no_turn_feedback(evaluator):
    result = evaluator.evaluate(make_turns([A], trust=EARLY_ADVICE_TRUST))
    assert turn_feedback(result) == []


def test_listening_turns_have_no_improve_turn_feedback(evaluator):
    result = evaluator.evaluate(make_turns([E, PA, PR, OT]))
    assert turn_feedback(result) == []


def test_good_turn_feedback_praises_first_occurrence_of_each_skill(evaluator):
    result = evaluator.evaluate(make_turns([OT, E, E, PR, PA, PR]))
    goods = turn_feedback(result, kind="good")
    # 共感（2回目）・質問（4回目）・言い換え（5回目）の初回だけを、発言順にほめる
    assert [f.turn_index for f in goods] == [1, 3, 4]
    assert goods[0].message.startswith("2回目の発言で")


def test_criticism_turn_is_not_praised(evaluator):
    turns = make_turns([C])
    turns[0].classification.matched_labels = [C, E]
    result = evaluator.evaluate(turns)
    assert turn_feedback(result, kind="good") == []
    assert [f.turn_index for f in turn_feedback(result)] == [0]


def test_multiple_labels_count_for_each_category(evaluator):
    turns = make_turns([PR])
    turns[0].classification.matched_labels = [PR, E]
    s = scores(evaluator.evaluate(turns))
    assert s["empathy"] == s["probe"] == 20


@pytest.mark.parametrize("key", ["early_advice", "criticism"])
def test_turn_feedback_suggests_next_action(key):
    # 指摘だけでなく、次にどうすればよいかを示す
    assert "ましょう" in RULES.turn_feedback[key]


# ---------------------------------------------------------------- 到達点のフィードバック


def test_outcome_feedback_when_reaching_honest(evaluator):
    stages = [Stage.GUARDED, Stage.HONEST, Stage.OPENING_UP]
    result = evaluator.evaluate(make_turns([E, E, E], stages=stages))
    assert RULES.outcome_feedback[Stage.HONEST]["message"] in [f.message for f in result.feedback]


def test_outcome_feedback_when_resistant(evaluator):
    stages = [Stage.RESISTANT, Stage.GUARDED]
    result = evaluator.evaluate(make_turns([C, E], stages=stages))
    outcome = RULES.outcome_feedback[Stage.RESISTANT]
    assert any(f.kind == "improve" and f.message == outcome["message"] for f in result.feedback)


def test_no_outcome_feedback_when_guarded_only(evaluator):
    result = evaluator.evaluate(make_turns([OT, OT]))
    outcome_messages = {v["message"] for v in RULES.outcome_feedback.values()}
    assert not outcome_messages & {f.message for f in result.feedback}


# ---------------------------------------------------------------- 実際の対話（Session 経由）


@pytest.fixture(params=[s.id for s in load_all_scenarios()])
def session(request):
    scenario = next(s for s in load_all_scenarios() if s.id == request.param)
    return Session(scenario=scenario, knowledge=Knowledge.load_default())


def test_good_listening_dialogue_scores_high(session):
    for text in [
        "それはつらかったですね。",
        "大変なんですね。",
        "具体的にはどんなことがあったんですか？",
        "つまり、頼まれると断れずに抱え込んでしまうということですね。",
        "それはつらかったですね。",
    ]:
        session.send(text)
    result = session.evaluate()
    assert result.total >= 80
    assert turn_feedback(result) == []
    assert not any(f.kind == "improve" for f in result.feedback)


def test_advice_and_criticism_dialogue_scores_low(session):
    for text in ["上司に相談してみたらどうですか。", "気にしすぎですよ。", "甘えじゃないですか。"]:
        session.send(text)
    result = session.evaluate()
    assert result.total < 40
    assert {f.turn_index for f in turn_feedback(result)} >= {0, 2}
