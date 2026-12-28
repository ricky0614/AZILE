import json
from html import escape
from pathlib import Path

import pytest
from pyarrow import ipc
from streamlit.testing.v1 import AppTest

from azile.knowledge import load_all_scenarios

APP = Path(__file__).resolve().parents[1] / "app.py"
EMPATHY = "それはつらかったですね。"


def click(app, label):
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception


def choose_dialog_action(app, action, label):
    # AppTest in 1.40 reruns the whole script, so replay opening the dialog as well.
    app.button(key=f"request-{action}").click()
    click(app, label)


def send(app, text):
    app.chat_input[0].set_value(text).run()
    assert not app.exception


def html_text(container):
    return "\n".join(element.proto.body for element in container.get("html"))


def state_charts(app):
    # Streamlit renamed this element while keeping the chart payload.
    return app.get("vega_lite_chart") or app.get("arrow_vega_lite_chart")


def start(mode="学習モード"):
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    click(app, "練習を始める")
    app.radio(key="setup_mode").set_value(mode).run()
    click(app, "この設定で開始")
    return app


def test_setup_lists_scenarios_and_can_return_home():
    app = AppTest.from_file(str(APP)).run()
    assert html_text(app).count('<li class="azile-guide-card">') == 3
    click(app, "練習を始める")
    scenarios = load_all_scenarios()
    choice = app.radio(key="scenario_choice")
    assert choice.options == [
        f"{n}． **{scenario.title}**" for n, scenario in enumerate(scenarios, 1)
    ]
    for scenario, caption in zip(scenarios, choice.proto.captions, strict=True):
        profile = scenario.consultant_profile or scenario.description
        assert caption == f"**相談者：{scenario.consultant_name}**\n\n{profile}"
    assert any(f"全 {len(scenarios)} 件" in node.value for node in app.markdown)
    assert app.radio(key="setup_mode").options == ["**学習モード**", "**実践モード**"]
    click(app, "ホームに戻る")
    assert app.title[0].value == "AZILE 傾聴トレーニング"
    click(app, "練習を始める")
    scenario = scenarios[-1]
    app.radio(key="scenario_choice").set_value(scenario.id).run()
    click(app, "ホームに戻る")
    click(app, "練習を始める")
    assert app.radio(key="scenario_choice").value == scenario.id
    click(app, "この設定で開始")
    assert app.session_state.session.scenario.id == scenario.id
    assert scenario.opening in html_text(app)


@pytest.mark.parametrize("mode, learning", [("学習モード", True), ("実践モード", False)])
def test_mode_controls_cues_in_latest_exchange_and_history(mode, learning):
    app = start(mode)
    session = app.session_state.session
    assert app.button(key="request-end").disabled
    send(app, "   ")
    assert not session.turns
    assert app.session_state.page == "dialogue"
    send(app, EMPATHY)
    send(app, "気にしすぎですよ。")

    transcript = html_text(app.main)
    assert ("主分類" in transcript) is learning
    assert ("aria-valuemin=" in html_text(app.main)) is learning
    assert "気にしすぎですよ。" in transcript
    assert EMPATHY in transcript
    assert session.scenario.consultant_profile in transcript
    assert not app.sidebar.get("html")
    assert not app.expander
    assert "学習のターン" not in transcript
    progress = [element.proto for element in app.main.get("progress")]
    assert len(progress) == 1
    assert f"残り {session.max_turns - 2} ターン" in progress[0].text
    assert progress[0].value == int(2 / session.max_turns * 100)
    if learning:
        assert f'max="100" value="{session.state.trust}"' in transcript
        assert f'aria-valuenow="{session.state.emotion}"' in transcript
        empathy_bubble = next(
            element.proto.body for element in app.main.get("html") if EMPATHY in element.proto.body
        )
        turn = session.turns[0]
        assert "主分類 共感・受容" in empathy_bubble
        assert "根拠:" in empathy_bubble
        assert f"信頼度 {turn.state_after.trust - turn.state_before.trust:+d}" in empathy_bubble
        assert f"感情 {turn.state_after.emotion - turn.state_before.emotion:+d}" in empathy_bubble
        assert "検出" not in empathy_bubble
    assert not app.radio

    click(app, "対話を終了")
    choose_dialog_action(app, "end", "終了して評価を見る")
    assert app.title[0].value == "評価と振り返り"
    assert "主分類" in html_text(app.tabs[2])
    assert len(state_charts(app)) == 2


def test_history_stays_in_user_selected_state_after_sending():
    app = start()
    assert app.toggle(key="show_history").value
    send(app, EMPATHY)
    send(app, "もう少し詳しく聞かせてください。")
    opening = app.session_state.session.opening
    assert opening in html_text(app.main)
    assert EMPATHY in html_text(app.main)

    app.toggle(key="show_history").set_value(False).run()
    assert EMPATHY not in html_text(app.main)
    send(app, "話してくれてありがとうございます。")
    assert not app.toggle(key="show_history").value
    assert opening not in html_text(app.main)
    assert EMPATHY not in html_text(app.main)
    assert "話してくれてありがとうございます。" in html_text(app.main)

    app.toggle(key="show_history").set_value(True).run()
    send(app, "なるほど。")
    assert app.toggle(key="show_history").value
    assert opening in html_text(app.main)
    assert EMPATHY in html_text(app.main)

    app.toggle(key="show_history").set_value(False).run()
    click(app, "最初からやり直す")
    choose_dialog_action(app, "reset", "破棄してやり直す")
    assert app.toggle(key="show_history").value


def test_multi_sentence_cues_show_segment_order_and_evidence():
    app = start("学習モード")
    send(app, "それはつらかったですね。どうして休めなかったんですか？")

    transcript = html_text(app.main)
    assert transcript.count("文ごとの分類") == 1
    assert "根拠:" in transcript
    empathy_index = transcript.index("それはつらかったですね。」→共感・受容")
    probe_index = transcript.index("どうして休めなかったんですか？」→掘り下げ質問")
    assert empathy_index < probe_index


@pytest.mark.parametrize(
    "action, confirm, destination",
    [
        ("end", "終了して評価を見る", "evaluation"),
        ("reset", "破棄してやり直す", "dialogue"),
        ("settings", "破棄して設定に戻る", "setup"),
    ],
)
def test_dialogue_actions_require_confirmation(action, confirm, destination):
    app = start()
    assert not app.sidebar.button
    assert all(button.key.startswith("request-") for button in app.main.button)
    send(app, EMPATHY)
    session = app.session_state.session

    app.button(key=f"request-{action}").click().run()
    assert app.session_state.page == "dialogue"
    assert not app.chat_input[0].proto.disabled
    choose_dialog_action(app, action, "キャンセル")
    assert app.session_state.session is session
    assert len(session.turns) == 1
    assert not app.chat_input[0].proto.disabled

    app.button(key=f"request-{action}").click().run()
    choose_dialog_action(app, action, confirm)
    assert app.session_state.page == destination
    if destination == "dialogue":
        assert app.session_state.session is not session
        assert not app.session_state.session.turns
    elif destination == "setup":
        assert "session" not in app.session_state
    else:
        assert app.session_state.session is session
        assert not app.chat_input


def test_empty_dialogue_can_be_reset_or_left_without_confirmation():
    app = start()
    first = app.session_state.session
    assert app.button(key="request-end").disabled
    click(app, "最初からやり直す")
    assert app.session_state.session is not first
    assert not app.session_state.session.turns
    click(app, "設定を変更")
    assert app.session_state.page == "setup"
    assert "session" not in app.session_state


def test_review_uses_recorded_history_and_turn_indices():
    app = start("実践モード")
    for utterance in (
        f"{EMPATHY}どうして休めなかったんですか？",
        "気にしすぎですよ。",
        "なるほど。",
    ):
        send(app, utterance)
    session = app.session_state.session
    click(app, "対話を終了")
    choose_dialog_action(app, "end", "終了して評価を見る")

    result = session.evaluate()
    score_card = html_text(app.tabs[0])
    assert "<figcaption>総合点</figcaption>" in score_card
    assert f"<strong>{result.total}</strong><small> / {result.max_total} 点</small>" in score_card
    assert any("ルールに基づきます" in caption.value for caption in app.caption)
    for category in result.categories:
        item = next(
            progress.proto
            for progress in app.get("progress")
            if category.name in progress.proto.text
        )
        assert item.value == int(category.score / category.max_score * 100)
    assert any(progress.proto.value == 0 for progress in app.get("progress"))
    assert any("良かった点" in node.value for node in app.markdown)
    assert any("改善点" in node.value for node in app.markdown)
    charts = state_charts(app)
    specs = [json.loads(chart.proto.spec) for chart in charts]
    states = [session.turns[0].state_before, *(turn.state_after for turn in session.turns)]
    expected = [
        {"ターン": state.turn, "信頼度": state.trust, "感情": state.emotion} for state in states
    ]
    assert [spec["encoding"]["y"]["scale"]["domain"] for spec in specs] == [
        [0, 100],
        [-100, 100],
    ]
    for chart in charts:
        assert ipc.open_stream(chart.proto.data.data).read_all().to_pylist() == expected

    assert [pane.label for pane in app.tabs] == ["総合評価", "状態推移", "発話別評価"]
    assert not app.selectbox
    assert not app.expander
    review = app.tabs[2]
    opening, *exchanges = [message.proto.body for message in review.get("html")]
    assert f'class="azile-utterance">{escape(session.opening)}<' in opening
    assert len(exchanges) == 2 * len(session.turns)
    assert "文ごとの分類" in exchanges[0]
    assert "根拠:" in exchanges[0]
    for index, turn in enumerate(session.turns):
        user, after = exchanges[2 * index : 2 * index + 2]
        assert f'class="azile-utterance">{escape(turn.user_text)}<' in user
        assert f'class="azile-utterance">{escape(turn.reply)}<' in after
        assert turn.classification.label.display_name in user
        assert f"信頼度 {turn.state_after.trust - turn.state_before.trust:+d}" in user
        assert f"感情 {turn.state_after.emotion - turn.state_before.emotion:+d}" in user
        expected_notes = [item for item in result.feedback if item.turn_index == turn.index]
        for item in expected_notes:
            assert escape(item.message) in user
        assert user.count("<li>") == len(expected_notes)
        assert ("この発話への個別フィードバックはありません。" in user) == (not expected_notes)
        assert "azile-turn-feedback" not in after
        assert user.count("<strong>良かった点</strong>") == any(
            item.kind == "good" for item in expected_notes
        )
        assert user.count("<strong>改善点</strong>") == any(
            item.kind == "improve" for item in expected_notes
        )
    assert any("個別フィードバックはありません。" in user for user in exchanges[::2])
    overview = app.tabs[0]
    for item in result.feedback:
        if item.turn_index is None:
            assert any(
                item.message in note.value
                for note in [*overview.get("success"), *overview.get("warning")]
            )


def test_turn_limit_automatically_evaluates_and_retry_starts_fresh():
    app = start("実践モード")
    completed = app.session_state.session
    for _ in range(completed.max_turns):
        send(app, EMPATHY)
    assert completed.finished
    assert app.title[0].value == "評価と振り返り"

    click(app, "同じ条件で再挑戦")
    fresh = app.session_state.session
    assert app.session_state.page == "dialogue"
    assert fresh is not completed
    assert fresh.turns == []
    assert fresh.scenario.id == completed.scenario.id
    assert app.session_state.mode == "実践モード"

    send(app, EMPATHY)
    click(app, "対話を終了")
    choose_dialog_action(app, "end", "終了して評価を見る")
    click(app, "ホームに戻る")
    assert app.title[0].value == "AZILE 傾聴トレーニング"
    assert "session" not in app.session_state
