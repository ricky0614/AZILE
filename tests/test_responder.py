"""応答生成: 聞かれたことに答える・繰り返さない・心を開くまで話さない、の確認。"""

from pathlib import Path

import pytest
import yaml

from azile.knowledge import load_all_scenarios
from azile.models import Classification, ConsultantState, Label, Stage
from azile.responder import (
    Responder,
    is_backchannel,
    is_closed_question,
    is_contextual_followup,
)
from azile.session import Knowledge, Session

SCENARIOS = {s.id: s for s in load_all_scenarios()}
SCENARIO_TOPIC_CHECKS = yaml.safe_load(
    (Path(__file__).parent / "cases" / "scenario_topic_checks.yaml").read_text("utf-8")
)


def _session(scenario_id="university_friendship"):
    return Session(scenario=SCENARIOS[scenario_id], knowledge=Knowledge.load_default())


def _fact(session, fact_id):
    return session.scenario.fact(fact_id)


def test_answers_the_topic_that_was_asked():
    s = _session()
    turn = s.send("いつ頃からそう感じていますか？")
    assert _fact(s, "since").text in turn.reply


def test_closed_question_gets_short_answer():
    s = _session()
    turn = s.send("喧嘩をしたわけではない、ということですか？")
    assert turn.reply.startswith(_fact(s, "fight").short)


def test_holds_back_when_trust_is_not_enough():
    s = _session()
    turn = s.send("連絡は取っていますか？")
    assert turn.reply == _fact(s, "chat").hold
    assert "chat" not in s.responder.revealed


def test_asking_again_refers_to_what_was_said():
    s = _session()
    s.send("いつ頃からそう感じていますか？")
    turn = s.send("それはいつからでしたっけ？")
    assert turn.reply.startswith("さっきも話しましたけど、")


def test_contextual_followup_answers_from_the_most_recently_revealed_fact():
    s = _session("work_stress")
    s.send("仕事の量はどれくらい多いんですか？")
    turn = s.send("その続きはどうなりましたか？")

    assert turn.reply == _fact(s, "workload").follow_up


def test_paraphrase_of_known_fact_is_confirmed():
    s = _session("work_stress")
    s.send("いつ頃からですか？")
    turn = s.send("4月から、ということなんですね。")
    assert "さっきも" not in turn.reply


def test_question_is_answered_even_when_stage_changes():
    s = _session()
    for text in ["それはつらかったですね。", "もう少し詳しく教えてください。"]:
        s.send(text)
    before = s.state.stage
    turn = s.send("喧嘩をしたわけではない、ということですか？")
    assert turn.state_after.stage != before  # 心を開いた瞬間
    assert turn.reply.startswith(_fact(s, "fight").short)


def test_stage_transition_uses_next_fact_if_entry_fact_was_already_revealed():
    s = _session("work_stress")
    s.send("上司には何を頼まれるんですか？")
    assert "boss" in s.responder.revealed

    s.send("それはつらかったですね。")
    turn = s.send("それは大変でしたね。")

    assert turn.state_after.stage.value == "opening_up"
    assert _fact(s, "colleagues").text in turn.reply
    assert turn.reply not in s.scenario.stuck


@pytest.mark.parametrize("scenario_id", SCENARIOS)
@pytest.mark.parametrize(
    "text",
    ["具体的にはどんなことがあったんですか？", "それはつらかったですね。", "うん", "なるほど。"],
)
def test_same_input_never_gets_the_same_reply_twice_in_a_row(scenario_id, text):
    s = _session(scenario_id)
    replies = [s.send(text).reply for _ in range(s.max_turns)]
    for prev, nxt in zip(replies, replies[1:], strict=False):
        assert prev != nxt


@pytest.mark.parametrize("scenario_id", SCENARIOS)
@pytest.mark.parametrize(
    "text",
    [
        "具体的にはどんなことがあったんですか？",
        "もう少し詳しく教えてください。",
        "それはつらかったですね。",
        "大変でしたね。",
        "なるほど。",
    ],
)
def test_generic_listening_phrases_do_not_hit_specific_topics(scenario_id, text):
    """よくある聞き方が、特定の話題に誤って当たらない（「具体的」の「体」など）。"""
    s = _session(scenario_id)
    assert s.responder.asked_facts(text) == []


@pytest.mark.parametrize(
    "case", SCENARIO_TOPIC_CHECKS, ids=lambda case: f"{case['scenario']}-{case['fact']}"
)
def test_scenario_specific_questions_reach_the_intended_fact(case):
    """相談者の話題に沿う質問が、シナリオの意図した事情を先に選ぶ。"""
    responder = Responder(SCENARIOS[case["scenario"]])

    matches = responder.asked_facts(case["prompt"])

    assert matches, case["prompt"]
    assert matches[0].id == case["fact"], (case["prompt"], [fact.id for fact in matches])


def test_helpers():
    assert is_closed_question("毎日遅いんですか？")
    assert not is_closed_question("どんなことがあったんですか？")
    assert not is_closed_question("それはつらかったですね。")
    assert is_backchannel("うん")
    assert is_backchannel("なるほど。")
    assert not is_backchannel("なるほど、それは大変でしたね。")
    assert is_contextual_followup("その続きはどうなりましたか？")
    assert not is_contextual_followup("それはつらかったですね。")


def test_question_helpers_ignore_closing_quotes():
    assert is_closed_question("毎日遅いんですか？』")
    assert is_contextual_followup("その続きはどうなりましたか？』")


@pytest.mark.parametrize("emotion,band", [(-25, "unsettled"), (20, "relieved")])
def test_responder_adds_emotion_specific_reaction(emotion, band):
    scenario = SCENARIOS["work_stress"]
    responder = Responder(scenario)
    before = ConsultantState(trust=40, emotion=0, stage=Stage.GUARDED)
    after = ConsultantState(trust=40, emotion=emotion, stage=Stage.GUARDED)

    reply = responder.reply(Classification(label=Label.OTHER), before, after, "なるほど。")

    assert reply.startswith(scenario.emotion_responses[band][0])


# --- 1回の返答のまとめ方（反応1つ＋中身1つ） -------------------------------

SCRIPT = [
    "それはつらいですね。具体的にはどんなことがあったのですか。",
    "なるほど。何か喧嘩をしたりしたわけではない、ということですか。",
    "普段は二人で帰っていたのですか。それともみんなで？",
    "それは寂しいですね。",
    "誰かに相談はしましたか？",
    "つまり、ずっと一人で抱えていたんですね。",
    "どうしてそうなったと思いますか？",
    "本当はどうしたいですか？",
    "うん",
    "なるほど",
    "大変でしたね。もう少し教えてください。",
    "そうなんですね。",
]


def _fact_texts(scenario):
    return [t for f in scenario.facts for t in (f.text, f.short, f.follow_up) if t]


def _reaction_texts(scenario):
    texts = [r for by_label in scenario.responses.values() for rs in by_label.values() for r in rs]
    texts += [r for rs in scenario.emotion_responses.values() for r in rs]
    return texts


def _count_in(reply, texts):
    """reply に含まれる文の数（「そうです。」が「そうです。〜」の一部として数えられないよう、
    ほかの一致の一部になっているものは除く）。"""
    hits = {t for t in texts if t in reply}
    return sum(1 for t in hits if not any(t != u and t in u for u in hits))


@pytest.mark.parametrize("scenario_id", SCENARIOS)
def test_each_reply_has_at_most_one_reaction_and_one_fact(scenario_id):
    s = _session(scenario_id)
    facts = _fact_texts(s.scenario)
    reactions = _reaction_texts(s.scenario)
    for text in SCRIPT:
        if s.finished:
            break
        turn = s.send(text)
        n_facts = _count_in(turn.reply, facts)
        n_reactions = _count_in(turn.reply, reactions)
        # 段階が変わった直後だけは「答え＋段階のセリフ」で事情2つまで
        limit = 2 if turn.state_before.stage != turn.state_after.stage else 1
        assert n_facts <= limit, (text, turn.reply)
        assert n_reactions <= 1, (text, turn.reply)


def test_backchannel_sentence_does_not_add_an_extra_fact():
    """「なるほど。〜ですか。」の「なるほど」で、別の事情を話し始めない。"""
    s = _session()
    s.send("それはつらいですね。")
    turn = s.send("なるほど。何か喧嘩をしたりしたわけではない、ということですか。")
    assert _fact(s, "who").text not in turn.reply
    assert "who" not in s.responder.revealed


def test_answered_question_is_not_followed_by_stuck_line():
    s = _session()
    for text in ["それはつらいですね。", "大変でしたね。"]:
        s.send(text)
    turn = s.send("普段は二人で帰っていたのですか。それともみんなで？")
    assert not any(line in turn.reply for line in s.scenario.stuck)


def test_unused_facts_are_not_marked_as_told():
    s = _session()
    for text in SCRIPT[:4]:
        s.send(text)
    told = [f for f in s.scenario.facts if f.id in s.responder.revealed]
    said = "".join(t.reply for t in s.turns)
    for f in told:
        assert any(t and t in said for t in (f.text, f.short, f.again)), f.id


def test_resistant_entry_line_is_not_repeated():
    s = _session()
    first = s.send("気にしすぎだよ").reply
    s.send("それはつらかったですね。")  # 反発から少し戻る
    s.send("大変でしたね。")
    again = s.send("それは甘えじゃないですか。")
    assert again.state_after.stage.value == "resistant"
    assert again.reply != first
