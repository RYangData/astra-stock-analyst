"""Chat view — talk to the orchestrator agent.

Routes free-text questions through agents.orchestrator.Orchestrator, which has
all the financial tools and decides which to call. Keeps a simple message
history in session state.
"""

from __future__ import annotations

import streamlit as st

from agents.orchestrator import Orchestrator


def render() -> None:
    st.title("💬 Ask the Analyst")
    st.caption("Backed by the orchestrator agent — same tools as the dashboard, via Claude.")

    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = []

    for role, text in st.session_state["chat_history"]:
        with st.chat_message(role):
            st.markdown(text)

    prompt = st.chat_input("e.g. compare NVDA and AMD on forward P/E and guidance")
    if not prompt:
        return

    st.session_state["chat_history"].append(("user", prompt))
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Analyzing…"):
            try:
                answer = Orchestrator().ask(prompt)
            except Exception as e:  # noqa: BLE001
                answer = f"Sorry — the analyst hit an error: {e}"
        st.markdown(answer)

    st.session_state["chat_history"].append(("assistant", answer))
