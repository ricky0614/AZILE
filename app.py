"""AZILE の画面（Streamlit）。起動: streamlit run app.py"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from html import escape
from inspect import signature

import streamlit as st

from azile.knowledge import Scenario, load_all_scenarios
from azile.models import EvaluationResult, Feedback, Turn
from azile.session import Knowledge, Session

MAIN_COLOR = "#287E80"
TEXT_COLOR = "#173849"
ACCENT_COLOR = "#D9EFEB"
SCENARIO_SCROLL_THRESHOLD = 3
LEARNING = "学習モード"
PRACTICE = "実践モード"
MODES = {
    LEARNING: "信頼度や感情の変化と発話の分類を見ながら、相談者への応答を学びます。",
    PRACTICE: "相談者の言葉を頼りに練習し、対話を終えてから状態の変化を振り返ります。",
}
# Older supported Streamlit versions provide a scroll area without automatic scrolling.
HAS_AUTOSCROLL = "autoscroll" in signature(st.container).parameters
ACTION_TEXT = {
    "end": ("対話を終了", "ここまでの発話を評価します。", "終了して評価を見る"),
    "reset": ("最初からやり直す", "現在の発話を破棄します。", "破棄してやり直す"),
    "settings": ("設定を変更", "現在の発話を破棄します。", "破棄して設定に戻る"),
}

# Streamlit 1.40 truncates the CSS class derived from a key at its first hyphen.
STYLE = f"""
<style>
.st-key-azile_layout {{
    --azile-main: {MAIN_COLOR};
    --azile-text: {TEXT_COLOR};
    --azile-accent: {ACCENT_COLOR};
    max-inline-size: 72rem;
    margin-inline: auto;
}}
[data-testid="stMainBlockContainer"]:has(.st-key-azile_layout) {{
    padding-block: 3rem 1rem;
}}
[data-testid="stMainBlockContainer"]:has(.st-key-azile_dialogue) {{
    --azile-dialogue-top: 4.25rem;
    --azile-dialogue-bottom: max(1rem, env(safe-area-inset-bottom));
    padding-block: var(--azile-dialogue-top) var(--azile-dialogue-bottom);
}}
.st-key-azile_hero {{
    padding: clamp(1.25rem, 5vw, 3rem);
    border-radius: 1.25rem;
    background: var(--azile-accent);
}}
.st-key-azile_hero h1 {{ font-size: clamp(1.8rem, 4vw, 3.3rem); }}
.st-key-azile_hero button {{ min-block-size: 3rem; padding-inline: 1.5rem; }}
.azile-guide {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    grid-auto-rows: 1fr;
    gap: .75rem;
    margin: 0;
    padding: 0;
    list-style: none;
}}
.azile-guide-card {{
    min-inline-size: 0;
    padding: .85rem 1rem;
    border: 1px solid #bfcfcf;
    border-radius: .75rem;
    line-height: 1.6;
    overflow-wrap: anywhere;
}}
.azile-guide-card p {{ margin: .35rem 0 0; }}
.st-key-azile_layout [class*="st-key-azile_choice_"] [role="radiogroup"] {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: .55rem;
}}
[class*="st-key-azile_choice_"] [role="radiogroup"] > :is(label, div:has(> label)) {{
    box-sizing: border-box;
    position: relative;
    padding: .75rem .9rem;
    margin: 0;
    border: 2px solid #bfcfcf;
    border-radius: .65rem;
    background: white;
    min-inline-size: 0;
    overflow-wrap: anywhere;
}}
[class*="st-key-azile_choice_"] [role="radiogroup"] p {{
    color: var(--azile-text);
    line-height: 1.55;
    overflow-wrap: anywhere;
}}
[class*="st-key-azile_choice_"] [role="radiogroup"] [data-testid="stCaptionContainer"] {{
    color: var(--azile-text);
    opacity: 1;
}}
.st-key-azile_choice_scenario [role="radiogroup"] label p strong {{
    font-size: 1.025rem;
}}
.st-key-azile_choice_scenario [role="radiogroup"] p:has(+ p) {{
    margin-bottom: .2rem;
}}
/* Some versions render the caption beside the label. Extend the label's hit area over it. */
[class*="st-key-azile_choice_"] [role="radiogroup"] > div > label {{
    position: static;
    margin: 0;
}}
[class*="st-key-azile_choice_"] [role="radiogroup"] > div > label::before {{
    content: "";
    position: absolute;
    inset: 0;
    z-index: 1;
    cursor: pointer;
}}
[class*="st-key-azile_choice_"] [role="radiogroup"] > :is(label, div):has(input:checked) {{
    background: var(--azile-accent);
    border-color: var(--azile-main);
}}
.azile-score {{
    display: grid;
    justify-items: center;
    align-content: center;
    gap: .45rem;
    margin: 0;
    padding: .65rem 1rem;
    background: var(--azile-accent);
    border-radius: .75rem;
}}
.azile-score figcaption {{ font-weight: 700; }}
.azile-score-ring {{
    inline-size: min(100%, 9rem);
    aspect-ratio: 1;
    border-radius: 50%;
    display: grid;
    place-items: center;
    background: conic-gradient(var(--azile-main) var(--azile-score-share), #b5ceca 0);
}}
.azile-score-ring > span {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    inline-size: 84%;
    aspect-ratio: 1;
    border-radius: 50%;
    background: white;
    line-height: 1.25;
}}
.azile-score-ring strong {{ font-size: clamp(1.5rem, 3vw, 2.3rem); }}
.st-key-azile_score_overview {{ gap: .6rem; }}
.st-key-azile_score_details {{ gap: .25rem; padding: .65rem .9rem; }}
.st-key-azile_score_details [data-testid="stProgress"] {{ gap: .2rem; }}
.st-key-azile_score_overview [class*="st-key-azile_feedback_"] {{
    gap: .4rem;
    padding: .65rem .9rem;
}}
/* Streamlit 1.40 puts padding on a separate wrapper for bordered containers. */
[data-testid="stVerticalBlockBorderWrapper"] > div > :is(
    .st-key-azile_score_details, [class*="st-key-azile_feedback_"]
) {{ padding: 0; }}
.st-key-azile_score_overview [data-testid="stAlertContainer"] {{
    padding: .45rem .75rem;
}}
[data-testid="stMainBlockContainer"]:has(.st-key-azile_evaluation) {{
    padding-block-start: 4rem;
}}
.st-key-azile_evaluation h1 {{
    font-size: clamp(1.7rem, 3vw, 2.25rem);
    padding-block: .15rem;
}}
.st-key-azile_evaluation {{
    gap: .65rem;
    min-block-size: calc(100dvh - 5rem);
    --azile-review-height: clamp(12rem, calc(100dvh - 16rem), 36rem);
}}
.st-key-azile_evaluation .vega-embed {{
    min-inline-size: 0;
    max-inline-size: 100%;
}}
.st-key-azile_evaluation .vega-embed > svg {{
    display: block;
    max-inline-size: 100%;
    block-size: auto;
}}
.st-key-azile_evaluation > :is(
    [data-testid="stLayoutWrapper"]:has(> .st-key-azile_evaluation_actions),
    [data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_evaluation_actions)
) {{
    margin-block-start: auto;
    padding-block: .55rem max(.2rem, env(safe-area-inset-bottom));
    border-block-start: 1px solid #d4e2e0;
}}
.st-key-azile_review_detail,
[data-testid="stLayoutWrapper"]:has(> .st-key-azile_review_detail),
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_review_detail) {{
    max-block-size: var(--azile-review-height);
}}
.st-key-azile_dialogue {{
    --azile-chat-height: clamp(10rem, 44dvh, 30rem);
    --azile-history-height: clamp(5rem, 18dvh, 10rem);
    --azile-latest-height: clamp(7rem, 32dvh, 16rem);
    min-inline-size: 0;
    gap: .55rem;
}}
.st-key-azile_thread,
[data-testid="stLayoutWrapper"]:has(> .st-key-azile_thread) {{
    max-block-size: var(--azile-chat-height);
}}
[data-testid="stLayoutWrapper"] > .st-key-azile_history,
[data-testid="stLayoutWrapper"]:has(> .st-key-azile_history),
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_history) {{
    max-block-size: var(--azile-history-height);
}}
[data-testid="stLayoutWrapper"] > .st-key-azile_latest,
[data-testid="stLayoutWrapper"]:has(> .st-key-azile_latest),
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_latest) {{
    max-block-size: var(--azile-latest-height);
}}
@media (min-height: 550px) {{
    .st-key-azile_dialogue {{
        flex: 0 0 auto;
        block-size: calc(100dvh - var(--azile-dialogue-top) - var(--azile-dialogue-bottom));
    }}
    .st-key-azile_dialogue > * {{ flex: 0 0 auto; }}
    /* The scroll container fills the space left by the visible controls and composer. */
    .st-key-azile_dialogue > :is(
        [data-testid="stLayoutWrapper"]:has(> .st-key-azile_thread),
        [data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_legacy_thread)
    ) {{
        flex: 1 1 0;
        min-block-size: 8rem;
        max-block-size: none;
    }}
    [data-testid="stLayoutWrapper"] > .st-key-azile_thread {{
        block-size: 100% !important;
        max-block-size: none;
    }}
    [data-testid="stVerticalBlockBorderWrapper"]:has(> div > .st-key-azile_legacy_thread) > div,
    .st-key-azile_legacy_thread {{ block-size: 100%; }}
    .st-key-azile_legacy_thread {{ gap: .45rem; }}
    .st-key-azile_legacy_thread > [data-testid="stVerticalBlockBorderWrapper"]:has(
        > div > :is(.st-key-azile_history, .st-key-azile_latest)
    ) {{
        flex: 1 1 0;
        min-block-size: 0;
        max-block-size: none;
    }}
    .st-key-azile_legacy_thread > [data-testid="stVerticalBlockBorderWrapper"]:has(
        > div > .st-key-azile_latest
    ) {{ flex-grow: 2; }}
}}
@media (max-width: 600px), (max-height: 549px) {{
    /* Keep the dialogue's page scroll separate from the previous screen's position. */
    [data-testid="stMainBlockContainer"]:has(.st-key-azile_dialogue) {{
        max-block-size: 100dvh;
        overflow-y: auto;
    }}
}}
.azile-consultant {{
    line-height: 1.55;
    overflow-wrap: anywhere;
}}
.azile-consultant-identity {{
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: .15rem .75rem;
}}
.azile-consultant h1 {{
    min-inline-size: 0;
    margin: 0;
    padding: .1rem 0;
    font-size: clamp(1.2rem, 2.5vw, 1.55rem);
    line-height: 1.5;
}}
.azile-consultant p {{ margin: 0; font-size: .95rem; line-height: 1.55; }}
.azile-state {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    align-items: start;
    gap: .4rem .75rem;
    padding: .45rem .65rem;
    border-radius: .6rem;
    background: var(--azile-accent);
    font-size: .925rem;
    line-height: 1.5;
    overflow-wrap: anywhere;
}}
.azile-trust-track {{
    display: block;
    inline-size: 100%;
    block-size: .75rem;
    appearance: none;
    background-color: #b5ceca;
    border: 0;
    border-radius: .4rem;
    margin-top: .3rem;
}}
.azile-trust-track::-webkit-progress-bar {{
    background: #b5ceca;
    border-radius: .4rem;
}}
.azile-trust-track::-webkit-progress-value {{
    background: var(--azile-main);
    border-radius: .4rem;
}}
.azile-trust-track::-moz-progress-bar {{
    background: var(--azile-main);
    border-radius: .4rem;
}}
.st-key-azile_dialogue [data-testid="stChatInput"],
.st-key-azile_dialogue [data-testid="stChatInput"] > div,
.st-key-azile_dialogue [data-testid="stChatInput"] [data-baseweb="textarea"],
.st-key-azile_dialogue [data-testid="stChatInput"] [data-baseweb="textarea"] > div,
.st-key-azile_dialogue [data-testid="stChatInput"] textarea {{
    background-color: white;
}}
.st-key-azile_dialogue [data-testid="stChatInput"] {{
    border-radius: .6rem;
}}
.st-key-azile_dialogue [data-testid="stChatInput"] textarea {{
    color: var(--azile-text);
}}
.st-key-azile_dialogue [data-testid="stChatInput"] textarea::placeholder {{
    color: #52676d;
    opacity: 1;
}}
.st-key-azile_dialogue [data-testid="stChatInput"] [data-baseweb="textarea"] {{
    border-color: #83999c;
}}
.st-key-azile_dialogue [data-testid="stChatInput"] :has(> textarea:focus) {{
    border-color: var(--azile-main);
}}
.st-key-azile_dialogue [data-testid="stChatInput"] button:enabled {{
    background-color: var(--azile-main);
    color: white;
}}
.st-key-azile_actions button, .st-key-azile_evaluation_actions button {{
    min-block-size: 2.75rem;
}}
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
    font-size: .925rem;
    white-space: pre-line;
}}
.azile-turn-feedback {{
    display: grid;
    gap: .35rem;
    margin-top: .55rem;
    font-size: .925rem;
}}
.azile-turn-feedback :is(section, p) {{
    margin: 0;
    padding: .45rem .6rem;
    border-radius: .4rem;
    background: #f7fbfa;
}}
.azile-turn-feedback .azile-feedback-improve {{ background: #fff4e2; }}
.azile-turn-feedback .azile-feedback-empty {{ color: #52676d; }}
.azile-turn-feedback strong {{ display: block; }}
.azile-turn-feedback ul {{ margin: .15rem 0 0; padding-inline-start: 1.1rem; }}
.azile-emotion-track {{
    position: relative;
    block-size: .4rem;
    margin-top: .2rem;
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
    [data-testid="stMainBlockContainer"]:has(.st-key-azile_layout):not(
        :has(.st-key-azile_dialogue, .st-key-azile_evaluation)
    ) {{
        padding-block-start: 2.9rem;
    }}
    .azile-message {{ max-width: 94%; }}
    .azile-guide {{ grid-template-columns: 1fr; }}
    .st-key-azile_layout .st-key-azile_choice_scenario [role="radiogroup"] {{
        grid-template-columns: 1fr;
    }}
    :is(.st-key-azile_actions, .st-key-azile_evaluation_actions)
        [data-testid="stHorizontalBlock"] {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: .35rem;
    }}
    :is(.st-key-azile_actions, .st-key-azile_evaluation_actions)
        :is([data-testid="column"], [data-testid="stColumn"]) {{
        min-inline-size: 0;
        inline-size: 100%;
    }}
    :is(.st-key-azile_actions, .st-key-azile_evaluation_actions)
        button {{
        padding-inline: .3rem;
        font-size: .925rem;
        overflow-wrap: anywhere;
    }}
    :is(.st-key-azile_actions, .st-key-azile_evaluation_actions) button p {{
        white-space: normal;
        overflow-wrap: anywhere;
    }}
}}
@media (max-width: 360px) {{
    .st-key-azile_layout .st-key-azile_choice_mode [role="radiogroup"] {{
        grid-template-columns: 1fr;
    }}
}}
</style>
"""


@st.cache_resource
def _scenarios() -> list[Scenario]:
    return load_all_scenarios()


def _navigate(page: str) -> None:
    st.session_state.page = page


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
    with st.container(key="azile_hero"):
        st.title("AZILE 傾聴トレーニング")
        st.write("聞き手として相談者の話を聴き、傾聴と相談対応を練習できます。")
        st.button("練習を始める", type="primary", on_click=_navigate, args=("setup",))
    st.subheader("使い方")
    steps = (
        ("シナリオ選択", "相談内容と練習モードを選びます。"),
        ("対話", "聞き手として、相談者に文章で応答します。"),
        ("振り返り", "評価と発話ごとのフィードバックを確認します。"),
    )
    cards = "".join(
        f'<li class="azile-guide-card"><strong>{n}. {escape(heading)}</strong>'
        f"<p>{escape(description)}</p></li>"
        for n, (heading, description) in enumerate(steps, 1)
    )
    st.html(f'<ol class="azile-guide" aria-label="使い方">{cards}</ol>')


def _remember_scenario() -> None:
    st.session_state.scenario_id = st.session_state.scenario_choice


def _setup() -> None:
    st.title("練習設定")
    scenarios = _scenarios()
    if not scenarios:
        st.warning("選べるシナリオがありません。")
        st.button("ホームに戻る", on_click=_navigate, args=("home",))
        return

    by_id = {scenario.id: scenario for scenario in scenarios}
    if st.session_state.get("scenario_choice") not in by_id:
        remembered = st.session_state.get("scenario_id")
        st.session_state.scenario_choice = remembered if remembered in by_id else scenarios[0].id
    labels = {scenario.id: f"{n}． **{scenario.title}**" for n, scenario in enumerate(scenarios, 1)}
    captions = [
        f"**相談者：{scenario.consultant_name}**\n\n"
        f"{scenario.consultant_profile or scenario.description}"
        for scenario in scenarios
    ]
    st.markdown(f"**相談シナリオ（全 {len(scenarios)} 件）**")
    list_size = {"height": 360} if len(scenarios) > SCENARIO_SCROLL_THRESHOLD else {}
    with st.container(key="azile_choice_scenario", **list_size):
        selected_id = st.radio(
            "相談シナリオ",
            list(by_id),
            index=None,
            format_func=labels.__getitem__,
            captions=captions,
            key="scenario_choice",
            on_change=_remember_scenario,
            label_visibility="collapsed",
        )

    st.markdown("**練習モード**")
    modes = tuple(MODES)
    with st.container(key="azile_choice_mode"):
        mode = st.radio(
            "練習モード",
            modes,
            index=modes.index(st.session_state.get("mode", LEARNING)),
            format_func=lambda name: f"**{name}**",
            captions=list(MODES.values()),
            key="setup_mode",
            label_visibility="collapsed",
        )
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
        details = "\n".join(
            f"「{segment.text}」→{segment.label.display_name}"
            f"（根拠: {'・'.join(segment.matched_keywords) or '文末'}）"
            for segment in classification.segments
        )
        labels += f"\n文ごとの分類\n{details}"
    elif classification.matched_keywords:
        labels += f" ／ 根拠: {'・'.join(classification.matched_keywords)}"
    else:
        labels += " ／ 根拠: キーワード一致なし"
    before, after = turn.state_before, turn.state_after
    changes = f"信頼度 {after.trust - before.trust:+d} ／ 感情 {after.emotion - before.emotion:+d}"
    if before.stage != after.stage:
        changes += f" ／ 段階 {before.stage.display_name} → {after.stage.display_name}"
    return labels, changes


def _turn_feedback_markup(items: Sequence[Feedback]) -> str:
    if not items:
        return (
            '<div class="azile-turn-feedback"><p class="azile-feedback-empty">'
            "この発話への個別フィードバックはありません。</p></div>"
        )
    headings = {"good": "良かった点", "improve": "改善点"}
    groups: dict[str, list[str]] = defaultdict(list)
    for item in items:
        groups[item.kind].append(item.message)
    notes = []
    for kind, messages in groups.items():
        style = ' class="azile-feedback-improve"' if kind == "improve" else ""
        heading = headings.get(kind, "フィードバック")
        entries = "".join(f"<li>{escape(message)}</li>" for message in messages)
        notes.append(f"<section{style}><strong>{heading}</strong><ul>{entries}</ul></section>")
    return f'<div class="azile-turn-feedback">{"".join(notes)}</div>'


def _message(
    speaker: str,
    text: str,
    *,
    listener: bool = False,
    turn: Turn | None = None,
    feedback: Sequence[Feedback] | None = None,
) -> None:
    style = "azile-message azile-message--listener" if listener else "azile-message"
    cues = ""
    if turn is not None:
        labels, changes = _turn_cues(turn)
        cues = f'<span class="azile-cues">{escape(labels)}<br>{escape(changes)}</span>'
    notes = _turn_feedback_markup(feedback) if feedback is not None else ""
    st.html(
        f'<div class="{style}"><strong class="azile-speaker">{escape(speaker)}</strong>'
        f'<span class="azile-utterance">{escape(text)}</span>{cues}{notes}</div>'
    )


def _exchange(turn: Turn, consultant: str, learning: bool) -> None:
    _message("あなた", turn.user_text, listener=True, turn=turn if learning else None)
    _message(consultant, turn.reply)


def _confirm_action(action: str, session: Session) -> None:
    if action == "end":
        if session.turns:
            _navigate("evaluation")
    elif action == "reset":
        _start(session.scenario, st.session_state.mode)
    else:
        _leave_practice("setup")


@st.dialog("対話の確認")
def _action_dialog(action: str, session: Session) -> None:
    _, prompt, confirm_label = ACTION_TEXT[action]
    if action == "end":
        st.write(prompt)
    else:
        st.warning(prompt)
    cancel, confirm = st.columns(2)
    if cancel.button("キャンセル", key="cancel-action", use_container_width=True):
        st.rerun()
    if confirm.button(
        confirm_label,
        key="confirm-action",
        type="primary" if action == "end" else "secondary",
        use_container_width=True,
    ):
        _confirm_action(action, session)
        st.rerun()


def _dialogue_actions(session: Session) -> None:
    with st.container(key="azile_actions"):
        for column, (action, (label, _, _)) in zip(st.columns(3), ACTION_TEXT.items(), strict=True):
            if column.button(
                label,
                key=f"request-{action}",
                disabled=action == "end" and not session.turns,
                use_container_width=True,
            ):
                if session.turns:
                    _action_dialog(action, session)
                elif action != "end":
                    _confirm_action(action, session)
                    st.rerun()


def _send() -> None:
    session: Session = st.session_state.session
    text = st.session_state.utterance.strip()
    if text and not session.finished:
        session.send(text)
        if session.finished:
            _navigate("evaluation")


def _learning_status(session: Session) -> None:
    state = session.state
    if state.emotion < 0:
        mood = "負"
    elif state.emotion > 0:
        mood = "正"
    else:
        mood = "中立"
    position = (state.emotion + 100) / 2
    st.html(
        '<div class="azile-state" role="group" aria-label="相談者の現在の状態">'
        f"<div>信頼度 <strong>{state.trust}</strong> / 100"
        f'<progress class="azile-trust-track" aria-label="信頼度" '
        f'max="100" value="{state.trust}"></progress></div>'
        f"<div>感情 <strong>{state.emotion:+d}</strong>（{mood}）"
        '<div class="azile-emotion-track" role="meter" aria-label="感情"'
        f' aria-valuemin="-100" aria-valuemax="100" aria-valuenow="{state.emotion}">'
        '<span class="azile-emotion-marker" '
        f'style="left:clamp(.2rem, {position}%, calc(100% - .2rem))"></span></div>'
        '<div class="azile-emotion-labels" aria-hidden="true">'
        "<span>−100</span><span>0</span><span>+100</span></div></div>"
        f"<div>段階 <strong>{escape(state.stage.display_name)}</strong></div></div>"
    )


def _dialogue_header(session: Session, learning: bool) -> None:
    scenario = session.scenario
    st.html(
        '<header class="azile-consultant"><div class="azile-consultant-identity">'
        f"<h1>{escape(scenario.consultant_name)}</h1>"
        f"<p>{escape(st.session_state.mode)}</p></div>"
        f"<p>{escape(scenario.consultant_profile)}</p>"
        "</header>"
    )
    st.progress(
        session.state.turn / session.max_turns,
        text=f"残り {session.max_turns - session.state.turn} ターン / 全 {session.max_turns}",
    )
    if learning:
        _learning_status(session)


def _dialogue(session: Session) -> None:
    scenario = session.scenario
    consultant = scenario.consultant_name
    learning = st.session_state.mode == LEARNING
    with st.container(key="azile_dialogue"):
        _dialogue_header(session, learning)
        _dialogue_actions(session)
        show_history = st.toggle("過去の発話を表示", value=True, key="show_history")

        if HAS_AUTOSCROLL:
            with st.container(height=680, border=True, key="azile_thread", autoscroll=True):
                if show_history or not session.turns:
                    _message(consultant, session.opening)
                turns = session.turns if show_history else session.turns[-1:]
                for turn in turns:
                    _exchange(turn, consultant, learning)
        else:
            # Without autoscroll, keep the latest exchange next to the composer.
            with st.container(key="azile_legacy_thread"):
                if show_history and session.turns:
                    with st.container(height=240, border=True, key="azile_history"):
                        _message(consultant, session.opening)
                        for turn in session.turns[:-1]:
                            _exchange(turn, consultant, learning)
                with st.container(height=256, border=True, key="azile_latest"):
                    if session.turns:
                        _exchange(session.turns[-1], consultant, learning)
                    else:
                        _message(consultant, session.opening)
        st.chat_input("聞き手として返答する", key="utterance", on_submit=_send)


def _state_charts(turns: list[Turn]) -> None:
    states = [turns[0].state_before, *(turn.state_after for turn in turns)]
    history = [
        {"ターン": state.turn, "信頼度": state.trust, "感情": state.emotion} for state in states
    ]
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
                    "height": 222,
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
                use_container_width=True,
            )


def _overall_feedback(items: list[Feedback]) -> None:
    good, improve = st.columns(2)
    for column, kind, heading in (
        (good, "good", "良かった点"),
        (improve, "improve", "改善点"),
    ):
        with column, st.container(border=True, key=f"azile_feedback_{kind}"):
            st.markdown(f"**{heading}**")
            group = [item for item in items if item.kind == kind]
            if group:
                notes = "\n".join(f"- {item.message}" for item in group)
                render = st.success if kind == "good" else st.warning
                render(notes)
            else:
                st.caption("該当するフィードバックはありません。")
    for item in items:
        if item.kind not in {"good", "improve"}:
            st.write(item.message)


def _group_feedback(
    session: Session, feedback: list[Feedback]
) -> tuple[list[Feedback], dict[int, list[Feedback]]]:
    turn_indices = {turn.index for turn in session.turns}
    by_turn: dict[int, list[Feedback]] = defaultdict(list)
    overall = []
    for item in feedback:
        if item.turn_index is not None and item.turn_index in turn_indices:
            by_turn[item.turn_index].append(item)
        else:
            overall.append(item)

    return overall, by_turn


def _review(session: Session, by_turn: dict[int, list[Feedback]]) -> None:
    consultant = session.scenario.consultant_name
    with st.container(height=576, key="azile_review_detail"):
        _message(consultant, session.opening)
        for turn in session.turns:
            _message(
                "あなた",
                turn.user_text,
                listener=True,
                turn=turn,
                feedback=by_turn.get(turn.index, ()),
            )
            _message(consultant, turn.reply)


def _score(result: EvaluationResult, overall: list[Feedback]) -> None:
    with st.container(key="azile_score_overview"):
        st.caption("評価結果は、AZILEで定義された分類・採点ルールに基づきます。")
        total, details = st.columns([1, 2], gap="small")
        share = result.total / result.max_total * 100 if result.max_total else 0
        total.html(
            '<figure class="azile-score"><figcaption>総合点</figcaption>'
            f'<div class="azile-score-ring" style="--azile-score-share:{share:.2f}%">'
            f"<span><strong>{result.total}</strong><small> / {result.max_total} 点</small></span>"
            "</div></figure>"
        )
        with details, st.container(border=True, key="azile_score_details"):
            st.markdown("**項目別評価**")
            for category in result.categories:
                ratio = category.score / category.max_score if category.max_score else 0
                label = f"{category.name}　{category.score} / {category.max_score} 点"
                st.progress(ratio, text=label)

        if overall:
            _overall_feedback(overall)


def _evaluation(session: Session) -> None:
    result = session.evaluate()
    overall, by_turn = _group_feedback(session, result.feedback)
    with st.container(key="azile_evaluation"):
        st.title("評価と振り返り")
        st.caption(f"{session.scenario.title} ／ {st.session_state.mode}")
        score, charts, review = st.tabs(["総合評価", "状態推移", "発話別評価"])
        with score:
            _score(result, overall)
        with charts:
            _state_charts(session.turns)
        with review:
            _review(session, by_turn)

        with st.container(key="azile_evaluation_actions"):
            retry, setup, home = st.columns(3)
            retry.button(
                "同じ条件で再挑戦",
                type="primary",
                on_click=_start,
                args=(session.scenario, st.session_state.mode),
                use_container_width=True,
            )
            setup.button(
                "別の設定で練習",
                on_click=_leave_practice,
                args=("setup",),
                use_container_width=True,
            )
            home.button(
                "ホームに戻る",
                on_click=_leave_practice,
                args=("home",),
                use_container_width=True,
            )


def main() -> None:
    st.set_page_config(page_title="AZILE 傾聴トレーニング", page_icon="💬", layout="wide")
    st.html(STYLE)
    page = st.session_state.setdefault("page", "home")
    session = st.session_state.get("session")
    with st.container(key="azile_layout"):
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
