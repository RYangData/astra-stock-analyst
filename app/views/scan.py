"""Thematic Trades Scan view — surface current plays, then analyze/track them.

Quick scan (scan_theme) or a deep-research brief (deep_dive) per candidate.
Results cache briefly so re-renders don't re-spend on the LLM.
"""

from __future__ import annotations

import streamlit as st

from models.schemas import ScanResult
from tools import thematic, tracking

_CONF_CHIP = {"high": "🟢", "medium": "🟡", "low": "🔴"}


@st.cache_data(ttl=1800, show_spinner=False)
def _scan(theme: str, max_candidates: int) -> ScanResult:
    return thematic.scan_theme(theme, max_candidates=max_candidates)


def render() -> None:
    st.title("🔭 Thematic Trades Scan")
    st.caption("Current daily/weekly plays across sectors — grounded in live web search.")

    c1, c2, c3 = st.columns([3, 1, 1])
    with c1:
        themes_raw = st.text_input(
            "Themes (comma-separated)", value="AI infrastructure, space, semiconductors"
        )
    with c2:
        per = st.number_input("Max / theme", 1, 10, 4)
    with c3:
        st.write("")
        st.write("")
        run = st.button("Run scan", type="primary", use_container_width=True)

    if not run:
        st.info("Enter themes and hit Run scan. Tip: AI, tech, space are good defaults.")
        return

    themes = [t.strip() for t in themes_raw.split(",") if t.strip()]
    for theme in themes:
        with st.spinner(f"Scanning {theme}…"):
            result = _scan(theme, int(per))

        st.subheader(f"🟢 {theme}")
        if result.summary:
            st.caption(result.summary)
        if not result.candidates:
            st.write("No candidates surfaced.")
            continue

        for cand in result.candidates:
            chip = _CONF_CHIP.get(cand.confidence, "⚪")
            cols = st.columns([1, 5, 2, 2])
            cols[0].markdown(f"**{cand.ticker}**")
            cols[1].markdown(
                f"{chip} {cand.thesis}"
                + (f"  \n*Catalyst:* {cand.catalyst}" if cand.catalyst else "")
            )
            if cols[2].button("Open coverage", key=f"an_{theme}_{cand.ticker}"):
                st.session_state["coverage_ticker"] = cand.ticker
                st.session_state["_pending_view"] = "📋 Coverage"
                st.rerun()
            if cols[3].button("★ Track", key=f"tr_{theme}_{cand.ticker}"):
                tracking.track(cand.ticker)
                st.toast(f"Tracking {cand.ticker}")
            if cand.sources:
                st.caption("Sources: " + " · ".join(cand.sources[:3]))
        st.divider()
