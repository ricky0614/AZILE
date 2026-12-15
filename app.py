"""AZILE の画面（Streamlit）。起動: streamlit run app.py"""

from __future__ import annotations

from collections import defaultdict
from html import escape
from inspect import signature

import streamlit as st

from azile.knowledge import Scenario, load_all_scenarios
from azile.models import Feedback, Turn
from azile.session import Knowledge, Session

MAIN_COLOR = "#287E80"
TEXT_COLOR = "#173849"
ACCENT_COLOR = "#D9EFEB"
LEARNING = "学習モード"
PRACTICE = "実践モード"
MODES = {
    LEARNING: "信頼度や感情の変化と発話の分類を見ながら、相談者への応答を学びます。",
    PRACTICE: "相談者の言葉を頼りに練習し、対話を終えてから状態の変化を振り返ります。",
}
# Older supported Streamlit versions provide a scroll area without automatic scrolling.
HAS_AUTOSCROLL = "autoscroll" in signature(st.container).parameters

STYLE = f"""
<style>
.st-key-azile-layout {{
    --azile-main: {MAIN_COLOR};
    --azile-text: {TEXT_COLOR};
    --azile-accent: {ACCENT_COLOR};
    max-inline-size: 94rem;
    margin-inline: auto;
}}
.st-key-azile-hero {{
    padding: clamp(1.25rem, 5vw, 3rem);
    border-radius: 1.25rem;
    background: var(--azile-accent);
}}
.st-key-azile-hero h1 {{ font-size: clamp(1.8rem, 4vw, 3.3rem); }}
.st-key-azile-hero button {{ min-block-size: 3rem; padding-inline: 1.5rem; }}
[class*="st-key-azile-scenario-"] {{
    padding: 1rem;
    border: 2px solid #BFCFCF;
    border-radius: .9rem;
    background: white;
    min-inline-size: 0;
}}
.st-key-azile-scenario-selected {{
    background: var(--azile-accent);
    border-color: var(--azile-main);
}}
.azile-scenario-copy {{ block-size: 11rem; overflow: auto; overflow-wrap: anywhere; }}
.azile-scenario-copy h3 {{ font-size: 1.12rem; padding-top: 0; }}
[class*="st-key-azile-scenario-"] button {{ inline-size: 100%; }}
.st-key-azile-score {{
    min-inline-size: 0;
    background: var(--azile-accent);
    border-radius: 1rem;
    padding: 1.25rem;
}}
.st-key-azile-actions {{
    margin-block: .75rem 1rem;
}}
.st-key-azile-actions button {{ min-block-size: 2.75rem; }}
.azile-message {{
    box-sizing: border-box;
    width: fit-content;
    max-width: min(90%, 42rem);
    padding: .65rem 1rem;
    border: 1px solid var(--azile-accent);
    border-radius: 1rem;
    background: white;
    color: var(--azile-text);
    line-height: 1.65;
    overflow-wrap: anywhere;
}}
.azile-message--listener {{ margin-left: auto; background: var(--azile-accent); }}
.azile-speaker {{ display: block; font-size: .8rem; font-weight: 650; }}
.azile-utterance {{ white-space: pre-wrap; }}
.azile-cues {{
    display: block;
    margin-top: .55rem;
    padding-top: .45rem;
    border-top: 1px solid var(--azile-main);
    font-size: .85rem;
}}
.azile-emotion-track {{
    position: relative;
    block-size: .65rem;
    border-radius: .5rem;
    background: linear-gradient(to right, #e9c5b5 0% 48%, #c6d3d8 48% 52%, #9bd1ca 52%);
}}
.azile-emotion-marker {{
    position: absolute;
    inset-block: -.16rem;
    inline-size: .24rem;
    transform: translateX(-50%);
    border-radius: .1rem;
    background: {TEXT_COLOR};
}}
.azile-emotion-labels {{ display: flex; justify-content: space-between; font-size: .78rem; }}
@media (max-width: 600px) {{
    .azile-message {{ max-width: 94%; }}
    .azile-scenario-copy {{ block-size: auto; }}
}}
</style>
"""


@st.cache_resource
def _scenarios() -> list[Scenario]:
    return load_all_scenarios()


def _navigate(page: str) -> None:
    st.session_state.page = page
    st.session_state.pop("pending_action", None)


def _leave_practice(page: str) -> None:
    st.session_state.pop("session", None)
    _navigate(page)


def _start(scenario: Scenario, mode: str) -> None:
    st.session_state.session = Session(scenario=scenario, knowledge=Knowledge.load_default())
    st.session_state.scenario_id = scenario.id
    st.session_state.mode = mode
    st.session_state.pop("show_history", None)
    _navigate("dialogue")


def _home() -> None:
    with st.container(key="azile-hero"):
        st.title("AZILE 傾聴トレーニング")
        st.write("聞き手として相談者の話を聴き、傾聴と相談対応を練習できます。")
        st.button("練習を始める", type="primary", on_click=_navigate, args=("setup",))
    st.subheader("練習モード")
    for column, (mode, description) in zip(st.columns(2), MODES.items(), strict=True):
        with column, st.container(border=True):
            st.markdown(f"**{mode}**")
            st.write(description)
    st.subheader("使い方")
    steps = (
        ("シナリオ選択", "相談内容と練習モードを選びます。"),
        ("対話", "聞き手として、相談者に文章で応答します。"),
        ("振り返り", "評価と発話ごとのフィードバックを確認します。"),
    )
    for number, (column, (heading, description)) in enumerate(
        zip(st.columns(3), steps, strict=True), start=1
    ):
        with column, st.container(border=True):
            st.markdown(f"**{number}. {heading}**")
            st.write(description)


def _select_scenario(scenario_id: str) -> None:
    st.session_state.scenario_id = scenario_id


def _setup() -> None:
    st.title("練習設定")
    st.subheader("相談シナリオ")
    scenarios = _scenarios()
    if not scenarios:
        st.warning("選べるシナリオがありません。")
        st.button("ホームに戻る", on_click=_navigate, args=("home",))
        return

    by_id = {scenario.id: scenario for scenario in scenarios}
    selected_id = st.session_state.get("scenario_id")
    if selected_id not in by_id:
        selected_id = scenarios[0].id

    for start in range(0, len(scenarios), 2):
        for offset, (column, scenario) in enumerate(
            zip(st.columns(2), scenarios[start : start + 2], strict=False)
        ):
            selected = scenario.id == selected_id
            card = "selected" if selected else str(start + offset)
            with column, st.container(key=f"azile-scenario-{card}"):
                st.html(
                    '<div class="azile-scenario-copy">'
                    f"<h3>{escape(scenario.title)}</h3>"
                    f"<p>{escape(scenario.description)}</p>"
                    f"<p><strong>{escape(scenario.consultant_name)}</strong> "
                    f"{escape(scenario.consultant_profile)}</p></div>"
                )
                st.button(
                    "✓ 選択中" if selected else f"{scenario.title}を選ぶ",
                    key=f"scenario-{scenario.id}",
                    disabled=selected,
                    on_click=_select_scenario,
                    args=(scenario.id,),
                )

    st.subheader("練習モード")
    modes = tuple(MODES)
    mode = st.radio(
        "練習モード",
        modes,
        index=modes.index(st.session_state.get("mode", LEARNING)),
        captions=list(MODES.values()),
        horizontal=True,
        label_visibility="collapsed",
    )
    st.caption("どちらのモードでも、終了後に評価と振り返りを確認できます。")
    start, home = st.columns(2)
    start.button(
        "この設定で開始",
        type="primary",
        on_click=_start,
        args=(by_id[selected_id], mode),
    )
    home.button("ホームに戻る", on_click=_navigate, args=("home",))


def _turn_cues(turn: Turn) -> tuple[str, str]:
    classification = turn.classification
    labels = f"主分類 {classification.label.display_name}"
    if any(label != classification.label for label in classification.matched_labels):
        detected = "・".join(label.display_name for label in classification.matched_labels)
        labels += f" ／ 検出 {detected}"
    if len(classification.segments) > 1:
        details = " ／ ".join(
            f"「{segment.text}」→{segment.label.display_name}"
            f"（根拠: {'・'.join(segment.matched_keywords) or '文末'}）"
            for segment in classification.segments
        )
        labels += f" ／ 文ごとの分類 {details}"
    before, after = turn.state_before, turn.state_after
    changes = f"信頼度 {after.trust - before.trust:+d} ／ 感情 {after.emotion - before.emotion:+d}"
    if before.stage != after.stage:
        changes += f" ／ 段階 {before.stage.display_name} → {after.stage.display_name}"
    return labels, changes


def _message(speaker: str, text: str, *, listener: bool = False, turn: Turn | None = None) -> None:
    style = "azile-message azile-message--listener" if listener else "azile-message"
    cues = ""
    if turn is not None:
        labels, changes = _turn_cues(turn)
        cues = f'<span class="azile-cues">{escape(labels)}<br>{escape(changes)}</span>'
    st.html(
        f'<div class="{style}"><strong class="azile-speaker">{escape(speaker)}</strong>'
        f'<span class="azile-utterance">{escape(text)}</span>{cues}</div>'
    )


def _exchange(turn: Turn, consultant: str, learning: bool) -> None:
    _message("あなた", turn.user_text, listener=True, turn=turn if learning else None)
    _message(consultant, turn.reply)


def _request_action(action: str) -> None:
    st.session_state.pending_action = action


def _cancel_action() -> None:
    st.session_state.pop("pending_action", None)


def _confirm_action(action: str, session: Session) -> None:
    if action == "end":
        if session.turns:
            _navigate("evaluation")
    elif action == "reset":
        _start(session.scenario, st.session_state.mode)
    else:
        _leave_practice("setup")


def _dialogue_actions(session: Session) -> bool:
    actions = {
        "end": ("対話を終了", "対話を終了し、ここまでの発話を評価しますか？", "終了して評価を見る"),
        "reset": ("最初からやり直す", "現在の発話を破棄し、最初からやり直しますか？", "やり直す"),
        "settings": ("設定を変更", "現在の発話を破棄し、練習設定に戻りますか？", "設定に戻る"),
    }
    pending = st.session_state.get("pending_action")
    if pending is None:
        columns = st.columns(3)
        for column, (action, (label, _, _)) in zip(columns, actions.items(), strict=True):
            column.button(
                label,
                key=f"request-{action}",
                disabled=action == "end" and not session.turns,
                on_click=_request_action,
                args=(action,),
                use_container_width=True,
            )
        return False

    _, prompt, confirm_label = actions[pending]
    st.warning(prompt)
    st.button("キャンセル", key="cancel-action", on_click=_cancel_action)
    st.button(
        confirm_label,
        key="confirm-action",
        on_click=_confirm_action,
        args=(pending, session),
    )
    return True


def _send() -> None:
    session: Session = st.session_state.session
    text = st.session_state.utterance.strip()
    if text and not session.finished and st.session_state.get("pending_action") is None:
        session.send(text)
        if session.finished:
            _navigate("evaluation")


def _learning_status(session: Session) -> None:
    state = session.state
    st.subheader("相談者の状態")
    st.progress(state.trust, text=f"信頼度　{state.trust} / 100")
    if session.turns:
        before = session.turns[-1].state_before
        st.caption(f"前ターンから {state.trust - before.trust:+d}")
    else:
        st.caption("対話開始時の信頼度")

    if state.emotion < 0:
        mood = "負"
    elif state.emotion > 0:
        mood = "正"
    else:
        mood = "中立"
    position = (state.emotion + 100) / 2
    st.markdown(f"**感情　{state.emotion:+d}（{mood}）**")
    st.html(
        '<div class="azile-emotion-track" role="meter" aria-label="感情"'
        f' aria-valuemin="-100" aria-valuemax="100" aria-valuenow="{state.emotion}">'
        '<span class="azile-emotion-marker" '
        f'style="left:clamp(.2rem, {position}%, calc(100% - .2rem))"></span></div>'
        '<div class="azile-emotion-labels" aria-hidden="true">'
        "<span>−100</span><span>0</span><span>+100</span></div>"
    )
    st.markdown(f"**段階**　{state.stage.display_name}")


def _dialogue_sidebar(session: Session, learning: bool) -> bool:
    scenario = session.scenario
    with st.sidebar:
        st.subheader("相談者")
        st.html(
            f"<p><strong>{escape(scenario.consultant_name)}</strong><br>"
            f"{escape(scenario.consultant_profile)}</p>"
        )
        return False


def _dialogue(session: Session) -> None:
    scenario = session.scenario
    consultant = scenario.consultant_name
    learning = st.session_state.mode == LEARNING
    _dialogue_sidebar(session, learning)
    st.title("対話")
    st.caption(f"{scenario.title} ／ {st.session_state.mode}")
    with st.container(key="azile-turn-progress"):
        st.progress(
            session.state.turn / session.max_turns,
            text=f"残り {session.max_turns - session.state.turn} ターン / 全 {session.max_turns}",
        )
    if learning:
        with st.expander("相談者の状態", expanded=False):
            _learning_status(session)

    with st.container(key="azile-actions"):
        confirming = _dialogue_actions(session)

    show_history = st.toggle("過去の発話を表示", value=True, key="show_history")

    if HAS_AUTOSCROLL:
        with st.container(height=400, border=True, key="azile-thread", autoscroll=True):
            if show_history or not session.turns:
                _message(consultant, session.opening)
            turns = session.turns if show_history else session.turns[-1:]
            for turn in turns:
                _exchange(turn, consultant, learning)
    else:
        # Keep the latest exchange next to the input even without native autoscroll.
        if show_history and session.turns:
            with st.container(height=240, border=True, key="azile-thread"):
                _message(consultant, session.opening)
                for turn in session.turns[:-1]:
                    _exchange(turn, consultant, learning)
        if session.turns:
            _exchange(session.turns[-1], consultant, learning)
        else:
            _message(consultant, session.opening)
    st.chat_input("聞き手として返答する", key="utterance", on_submit=_send, disabled=confirming)


def _state_charts(turns: list[Turn]) -> None:
    states = [turns[0].state_before, *(turn.state_after for turn in turns)]
    history = [
        {"ターン": state.turn, "信頼度": state.trust, "感情": state.emotion} for state in states
    ]
    st.subheader("相談者の状態の推移")
    st.caption("ターン 0 は、あなたが最初に発話する前の状態です。")
    charts = (
        ("信頼度", [0, 100], "0〜100。高いほど相談者が心を開いている状態です。"),
        ("感情", [-100, 100], "−100〜100。負は不快・苛立ち、正は安心を表します。"),
    )
    for column, (name, domain, description) in zip(st.columns(2), charts, strict=True):
        with column:
            st.markdown(f"**{name}**")
            st.caption(description)
            st.vega_lite_chart(
                spec={
                    "data": {"values": history},
                    "height": 260,
                    "config": {"axis": {"labelFontSize": 13, "titleFontSize": 14}},
                    "mark": {"type": "line", "point": True, "color": MAIN_COLOR},
                    "encoding": {
                        "x": {
                            "field": "ターン",
                            "type": "quantitative",
                            "axis": {"format": "d", "tickMinStep": 1},
                        },
                        "y": {
                            "field": name,
                            "type": "quantitative",
                            "scale": {"domain": domain, "nice": False},
                        },
                        "tooltip": [
                            {"field": "ターン", "type": "quantitative"},
                            {"field": name, "type": "quantitative"},
                        ],
                    },
                },
            )


def _feedback(item: Feedback) -> None:
    if item.kind == "good":
        st.success(f"良かった点　{item.message}")
    elif item.kind == "improve":
        st.warning(f"改善点　{item.message}")
    else:
        st.write(item.message)


def _overall_feedback(items: list[Feedback]) -> None:
    st.subheader("全体評価")
    good, improve = st.columns(2)
    for column, kind, heading in (
        (good, "good", "良かった点"),
        (improve, "improve", "改善点"),
    ):
        with column, st.container(border=True):
            st.markdown(f"**{heading}**")
            group = [item for item in items if item.kind == kind]
            for item in group:
                if kind == "good":
                    st.success(item.message)
                else:
                    st.warning(item.message)
            if not group:
                st.caption("該当するフィードバックはありません。")
    for item in items:
        if item.kind not in {"good", "improve"}:
            st.write(item.message)


def _review(session: Session, feedback: list[Feedback]) -> None:
    turn_indices = {turn.index for turn in session.turns}
    by_turn: dict[int, list[Feedback]] = defaultdict(list)
    overall = []
    for item in feedback:
        if item.turn_index is not None and item.turn_index in turn_indices:
            by_turn[item.turn_index].append(item)
        else:
            overall.append(item)

    if overall:
        _overall_feedback(overall)

    st.subheader("発話別の振り返り")
    previous = session.opening
    for turn in session.turns:
        with st.expander(f"ターン {turn.index + 1}", expanded=turn is session.turns[0]):
            _message("直前の相談者の発話", previous)
            _message("あなた", turn.user_text, listener=True, turn=turn)
            _message("相談者の返答", turn.reply)
            for item in by_turn.get(turn.index, ()):
                _feedback(item)
        previous = turn.reply


def _evaluation(session: Session) -> None:
    result = session.evaluate()
    st.title("評価と振り返り")
    st.caption(f"{session.scenario.title} ／ {st.session_state.mode}")
    st.caption("評価結果は、AZILEで定義された分類・採点ルールに基づきます。")
    total, breakdown = st.columns([1, 2])
    with total, st.container(key="azile-score"):
        st.metric("総合点", f"{result.total} / {result.max_total} 点")
        ratio = result.total / result.max_total if result.max_total else 0.0
        st.progress(ratio)
    with breakdown, st.container(border=True):
        st.subheader("項目別評価")
        for category in result.categories:
            ratio = category.score / category.max_score if category.max_score else 0
            st.progress(ratio, text=f"{category.name}　{category.score} / {category.max_score} 点")

    _state_charts(session.turns)
    _review(session, result.feedback)
    st.divider()
    retry, setup, home = st.columns(3)
    retry.button(
        "同じ条件で再挑戦",
        type="primary",
        on_click=_start,
        args=(session.scenario, st.session_state.mode),
    )
    setup.button("別の設定で練習", on_click=_leave_practice, args=("setup",))
    home.button("ホームに戻る", on_click=_leave_practice, args=("home",))


def main() -> None:
    st.set_page_config(page_title="AZILE 傾聴トレーニング", page_icon="💬", layout="wide")
    st.html(STYLE)
    page = st.session_state.setdefault("page", "home")
    session = st.session_state.get("session")
    with st.container(key="azile-layout"):
        if page == "setup":
            _setup()
        elif page == "dialogue" and session is not None:
            _dialogue(session)
        elif page == "evaluation" and session is not None and session.turns:
            _evaluation(session)
        else:
            _home()


if __name__ == "__main__":
    main()
