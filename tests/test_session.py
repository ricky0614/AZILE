import pytest

from azile.knowledge import load_all_scenarios
from azile.models import Label, Stage
from azile.session import Knowledge, Session


@pytest.fixture
def session():
    scenario = next(s for s in load_all_scenarios() if s.id == "work_stress")
    return Session(scenario=scenario, knowledge=Knowledge.load_default())


def test_empathy_builds_trust_and_reaches_honest(session):
    texts = [
        "それはつらかったですね。",
        "大変なんですね。",
        "具体的にはどんなことがあったんですか？",
        "断れないのがしんどいんですね。",
        "それはつらかったですね。",
    ]
    for t in texts:
        session.send(t)
    assert session.state.stage == Stage.HONEST
    assert session.turns[-1].reply == session.scenario.stage_entry[Stage.HONEST]


def test_criticism_makes_consultant_resistant(session):
    turn = session.send("それは甘えじゃないですか。")
    assert turn.state_after.stage == Stage.RESISTANT
    assert turn.reply == session.scenario.stage_entry[Stage.RESISTANT]


def test_early_advice_lowers_trust(session):
    before = session.state.trust
    turn = session.send("上司に相談してみたらどうですか。")
    assert turn.classification.label == Label.ADVICE
    assert session.state.trust < before


def test_session_finishes_after_max_turns(session):
    for _ in range(session.dialogue.rules.max_turns):
        session.send("なるほど。")
    assert session.finished
    with pytest.raises(RuntimeError):
        session.send("もう一度")


def test_evaluation_flags_early_advice_and_criticism(session):
    session.send("上司に相談してみたらどうですか。")
    session.send("気にしすぎですよ。")
    result = session.evaluate()
    scores = {c.key: c.score for c in result.categories}
    assert scores["advice_timing"] < 20
    assert scores["no_criticism"] < 20
    messages = [f.message for f in result.feedback if f.kind == "improve"]
    assert any("1回目" in m for m in messages)
    assert any("2回目" in m for m in messages)


def test_good_listening_scores_high(session):
    for t in [
        "それはつらかったですね。",
        "つまり、仕事を断れないということですね。",
        "具体的にはどんなことがあったんですか？",
        "大変なんですね。",
    ]:
        session.send(t)
    result = session.evaluate()
    assert result.total >= 80


# --- 結合テスト: 全シナリオで Session を通した対話フローを確認する ---

ALL_SCENARIOS = load_all_scenarios()


@pytest.fixture(params=ALL_SCENARIOS, ids=lambda s: s.id)
def any_session(request):
    return Session(scenario=request.param, knowledge=Knowledge.load_default())


def _possible_replies(session, stage):
    """指定段階で相談者が返しうる文の集合。"""
    replies = {r for texts in session.scenario.responses.get(stage, {}).values() for r in texts}
    if stage in session.scenario.stage_entry:
        replies.add(session.scenario.stage_entry[stage])
    return replies


def test_session_starts_with_scenario_opening(any_session):
    assert any_session.opening == any_session.scenario.opening
    assert any_session.state == any_session.dialogue.initial_state()
    assert any_session.turns == []
    assert not any_session.finished


def test_one_turn_classifies_updates_state_replies_and_records(any_session):
    initial = any_session.state
    turn = any_session.send("それはつらかったですね。")

    # 分類
    assert turn.classification.label == Label.EMPATHY
    # 状態更新
    assert turn.state_before == initial
    assert turn.state_after == any_session.state
    assert turn.state_after.turn == initial.turn + 1
    assert turn.state_after.trust > initial.trust
    # 返答（シナリオに定義された文から選ばれる）
    assert turn.reply in _possible_replies(any_session, turn.state_after.stage)
    # 履歴記録
    assert any_session.turns == [turn]
    assert turn.index == 0
    assert turn.user_text == "それはつらかったですね。"


def test_turn_history_is_chained(any_session):
    texts = ["それはつらかったですね。", "具体的にはどんなことがあったんですか？", "なるほど。"]
    for t in texts:
        any_session.send(t)
    turns = any_session.turns
    assert [t.index for t in turns] == list(range(len(texts)))
    assert [t.user_text for t in turns] == texts
    for prev, nxt in zip(turns, turns[1:], strict=False):
        assert prev.state_after == nxt.state_before


def test_full_flow_from_opening_to_evaluation(any_session):
    max_turns = any_session.dialogue.rules.max_turns
    while not any_session.finished:
        any_session.send("それはつらかったですね。")
    assert len(any_session.turns) == max_turns

    result = any_session.evaluate()
    assert result.categories
    assert result.total == sum(c.score for c in result.categories)
    assert 0 <= result.total <= result.max_total
    for c in result.categories:
        assert 0 <= c.score <= c.max_score


def test_send_after_finish_does_not_change_history(any_session):
    for _ in range(any_session.dialogue.rules.max_turns):
        any_session.send("なるほど。")
    turns_before = list(any_session.turns)
    state_before = any_session.state
    with pytest.raises(RuntimeError):
        any_session.send("もう一度")
    assert any_session.turns == turns_before
    assert any_session.state == state_before
