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
    # 本音の段階に入ったときのセリフ（facts の id 指定なら、その事情）を話す
    entry = session.scenario.stage_entry[Stage.HONEST]
    fact = session.scenario.fact(entry)
    assert (fact.text if fact else entry) in session.turns[-1].reply


def test_criticism_makes_consultant_resistant(session):
    turn = session.send("それは甘えじゃないですか。")
    assert turn.state_after.stage == Stage.RESISTANT
    assert turn.reply == session.scenario.stage_entry[Stage.RESISTANT]


def test_unsettled_emotion_reply_is_reached_in_a_real_dialogue(session):
    session.send("いつから遅くなったんですか？")
    session.send("それは甘えじゃないですか。")
    assert session.state.trust == 15
    assert session.state.emotion == -25

    turn = session.send("具体的にはどんなことがあったんですか？")

    assert turn.state_after.emotion == -25
    assert turn.reply.startswith("そのことを考えると、まだ気持ちが落ち着かなくて")


def test_early_advice_lowers_trust(session):
    before = session.state.trust
    turn = session.send("上司に相談してみたらどうですか。")
    assert turn.classification.label == Label.ADVICE
    assert session.state.trust < before


@pytest.mark.parametrize("text", ["", " \n\t "])
def test_empty_user_text_is_rejected_without_consuming_a_turn(session, text):
    initial_state = session.state

    with pytest.raises(ValueError, match="発話は空にできません"):
        session.send(text)

    assert session.state == initial_state
    assert session.turns == []


@pytest.mark.parametrize(
    "utterance, expected_score, expected_early_advice",
    [
        (
            "それはつらかったですね。上司に相談してみたらどうですか。",
            20,
            False,
        ),
        (
            "上司に相談してみたらどうですか。それはつらかったですね。",
            10,
            True,
        ),
    ],
)
def test_early_advice_evaluation_uses_state_at_each_sentence(
    session, utterance, expected_score, expected_early_advice
):
    session.send("それはつらかったですね。")
    session.send("それはつらかったですね。")
    session.send("具体的にはどんなことがあったんですか？")
    assert session.state.trust == 55

    turn = session.send(utterance)
    assert [segment.label for segment in turn.classification.segments] == [
        Label.EMPATHY if expected_score == 20 else Label.ADVICE,
        Label.ADVICE if expected_score == 20 else Label.EMPATHY,
    ]
    result = session.evaluate()
    advice_timing = next(
        category for category in result.categories if category.key == "advice_timing"
    )
    assert advice_timing.score == expected_score
    has_early_advice_feedback = any(
        item.turn_index == turn.index and "信頼関係ができる前" in item.message
        for item in result.feedback
    )
    assert has_early_advice_feedback is expected_early_advice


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


def test_academic_balance_scenario_supports_listening_to_honest_flow():
    scenario = next(s for s in load_all_scenarios() if s.id == "academic_balance")
    session = Session(scenario=scenario, knowledge=Knowledge.load_default())
    session.send("時間割はどうなっていますか？")
    for _ in range(4):
        turn = session.send("それはつらかったですね。")

    assert session.state.stage == Stage.HONEST
    assert scenario.fact("feeling").text in turn.reply
    assert session.evaluate().max_total == 100


# --- 結合テスト: 全シナリオで Session を通した対話フローを確認する ---

ALL_SCENARIOS = load_all_scenarios()


@pytest.fixture(params=ALL_SCENARIOS, ids=lambda s: s.id)
def any_session(request):
    return Session(scenario=request.param, knowledge=Knowledge.load_default())


def _known_texts(session):
    """相談者が話しうる文（返答はこれらをつなげたもの）。"""
    sc = session.scenario
    texts = {r for by_label in sc.responses.values() for rs in by_label.values() for r in rs}
    texts |= set(sc.stage_entry.values()) | set(sc.hold) | set(sc.stuck)
    for f in sc.facts:
        texts |= {t for t in (f.text, f.short, f.follow_up, f.hold, f.again) if t}
    return texts


def _is_made_of_known_texts(reply, texts):
    """reply がシナリオの文（と「さっきも話しましたけど、」）のつなぎ合わせかどうか。"""
    pieces = texts | {"さっきも話しましたけど、"}
    ok = [True] + [False] * len(reply)
    for i in range(len(reply)):
        if ok[i]:
            for p in pieces:
                if reply.startswith(p, i):
                    ok[i + len(p)] = True
    return ok[len(reply)]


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
    # 返答（シナリオに定義された文から組み立てられる）
    assert _is_made_of_known_texts(turn.reply, _known_texts(any_session))
    # 履歴記録
    assert any_session.turns == [turn]
    assert turn.index == 0
    assert turn.user_text == "それはつらかったですね。"


def test_multi_sentence_turn_updates_state_and_replies_in_sentence_order(session):
    turn = session.send("それはつらかったですね。どうして休めなかったんですか？")

    assert [segment.label for segment in turn.classification.segments] == [
        Label.EMPATHY,
        Label.PROBE,
    ]
    assert turn.state_after.turn == 1
    assert turn.state_after.trust == 45
    assert "そう言ってもらえると" in turn.reply
    assert "どうしてなんでしょうね" in turn.reply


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


# 2 文以上の相づちが続いても、前のターンとまったく同じ返答を繰り返さない
_MULTI_SENTENCE_BACKCHANNELS = [
    "分かりました。ゆっくり考えましょう。",
    "確かに。すみませんでした。",
    "はい。大丈夫ですよ。",
]


def test_multi_sentence_backchannels_never_repeat_the_previous_turn(any_session):
    replies = []
    i = 0
    while not any_session.finished:
        text = _MULTI_SENTENCE_BACKCHANNELS[i % len(_MULTI_SENTENCE_BACKCHANNELS)]
        replies.append(any_session.send(text).reply)
        i += 1
    for prev, nxt in zip(replies, replies[1:], strict=False):
        assert prev != nxt


def test_multi_sentence_other_only_turn_gets_a_single_reply(any_session):
    turn = any_session.send("分かりました。ゆっくり考えましょう。")
    assert [segment.label for segment in turn.classification.segments] == [
        Label.OTHER,
        Label.OTHER,
    ]
    # 相づちの 1 文ずつに返答を重ねず、シナリオの 1 文だけで返す
    assert turn.reply in _known_texts(any_session)


def test_backchannel_sentence_is_not_answered_separately_from_a_meaningful_one(any_session):
    turn = any_session.send("なるほど。それはつらかったですね。")
    assert [segment.label for segment in turn.classification.segments] == [
        Label.OTHER,
        Label.EMPATHY,
    ]
    # 「なるほど。」に事情を話してから共感に反応する、という順にはならない
    empathy_reaction = any_session.scenario.responses[Stage.GUARDED]["empathy"][0]
    assert turn.reply.startswith(empathy_reaction)
    # 事情は 1 つだけ話す（相づちの分まで話を進めない）
    assert len(any_session.responder.revealed) == 1
