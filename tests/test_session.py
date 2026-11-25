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
