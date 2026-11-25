"""AZILE の画面（Streamlit）。

起動: streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from azile.knowledge import load_all_scenarios
from azile.models import Stage
from azile.session import Knowledge, Session

st.set_page_config(page_title="AZILE 傾聴トレーニング", page_icon="💬")


@st.cache_resource
def _scenarios():
    return load_all_scenarios()


def _new_session(scenario) -> Session:
    return Session(scenario=scenario, knowledge=Knowledge.load_default())


# ---------------------------------------------------------------- サイドバー
scenarios = _scenarios()
with st.sidebar:
    st.header("シナリオ")
    scenario = st.selectbox("相談内容を選ぶ", scenarios, format_func=lambda s: s.title)
    if (
        "session" not in st.session_state
        or st.session_state.session.scenario.id != scenario.id
        or st.button("最初からやり直す")
    ):
        st.session_state.session = _new_session(scenario)
        st.session_state.show_result = False

session: Session = st.session_state.session

with st.sidebar:
    st.caption(f"**{scenario.consultant_name}**：{scenario.consultant_profile}")
    st.divider()
    st.subheader("相談者の状態")
    st.progress(session.state.trust / 100, text=f"信頼度 {session.state.trust}")
    st.progress((session.state.emotion + 100) / 200, text=f"感情 {session.state.emotion}")
    st.write(f"段階：{session.state.stage.display_name}")
    st.write(f"やりとり：{session.state.turn} / {session.dialogue.rules.max_turns}")
    # TODO(UI): 練習中は状態を隠すモードを用意する

# ---------------------------------------------------------------- 対話
st.title("AZILE 傾聴トレーニング")
st.caption(scenario.description + " あなたは聞き手として対応してください。")

with st.chat_message("assistant", avatar="🧑"):
    st.write(session.opening)

for turn in session.turns:
    with st.chat_message("user"):
        st.write(turn.user_text)
        st.caption(f"分類：{turn.classification.label.display_name}")
    avatar = "😠" if turn.state_after.stage == Stage.RESISTANT else "🧑"
    with st.chat_message("assistant", avatar=avatar):
        st.write(turn.reply)

if not session.finished and not st.session_state.show_result:
    if text := st.chat_input("相談者に話しかける"):
        session.send(text)
        st.rerun()

if session.turns and st.button("対話を終了して評価を見る", disabled=st.session_state.show_result):
    st.session_state.show_result = True
    st.rerun()

if session.finished:
    st.session_state.show_result = True

# ---------------------------------------------------------------- 評価
if st.session_state.show_result:
    result = session.evaluate()
    st.divider()
    st.header(f"評価：{result.total} / {result.max_total} 点")
    for c in result.categories:
        st.progress(c.score / c.max_score, text=f"{c.name}　{c.score} / {c.max_score}")
    st.subheader("良かった点")
    for f in [f for f in result.feedback if f.kind == "good"]:
        st.success(f.message)
    st.subheader("改善点")
    for f in [f for f in result.feedback if f.kind == "improve"]:
        st.warning(f.message)
