"""Stock Analyst dashboard — Streamlit entry point.

Run: uv run streamlit run app/dashboard.py  (or ./run.sh)

Name-centric IA: the unified **Coverage** page is the primary surface — one
scrolling factsheet per security (FA + valuation/peers + technicals + news +
sector). The left rail is your covered names (one click → coverage). Thematic
Scan and Chat are secondary surfaces that feed into coverage.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the project root importable when launched via `streamlit run`.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.views import chat, coverage, scan, sector_explorer, watchlist  # noqa: E402
from tools import tracking  # noqa: E402

st.set_page_config(page_title="Stock Analyst", page_icon="📈", layout="wide")

VIEWS = {
    "⭐ Watchlist": "watchlist",
    "📋 Coverage": "coverage",
    "🏭 Sector Analysis": "sector",
    "🔭 Thematic Scan": "scan",
    "💬 Chat": "chat",
}


# A pending-nav request set by buttons is applied BEFORE the radio is created on
# the next run — Streamlit forbids writing a widget-keyed value after the widget
# exists in the same run, so we stage it here.
if "_pending_view" in st.session_state:
    st.session_state["_view"] = st.session_state.pop("_pending_view")


def _readiness() -> None:
    """Show kickstart-refresh readiness: coverage %, freshness, last update."""
    from datetime import timezone
    from zoneinfo import ZoneInfo

    from tools import sector_agg, taxonomy

    root = taxonomy.load_tree("AI")
    total = len(root.all_stocks) if root else 0
    try:
        s = sector_agg.cache_status(total)
    except Exception:  # noqa: BLE001
        return
    if total == 0:
        return

    pct = s["coverage_pct"]
    # Is a refresh likely in progress? (recent activity but not yet full coverage)
    if s["scored"] == 0:
        st.warning("⏳ Warming up — no scores yet. The hourly refresh is starting…")
        st.progress(0)
        return

    label = "🟢 Live" if s["fresh_pct"] >= 60 else ("🟡 Refreshing" if pct < 95 else "🟢 Live")
    st.markdown(f"**Data readiness:** {label}")
    st.progress(min(pct, 100) / 100)
    et = s["latest"].replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/New_York"))
    st.caption(
        f"{s['scored']}/{s['total']} stocks scored ({pct}%) · "
        f"{s['fresh']} fresh · updated {et.strftime('%H:%M ET')}"
    )


def _open_coverage(ticker: str) -> None:
    st.session_state["coverage_ticker"] = ticker.upper()
    st.session_state["_pending_view"] = "📋 Coverage"


with st.sidebar:
    st.title("📈 Stock Analyst")
    st.caption("Equity coverage — FA · TA · relative · news · sector")

    # ── Readiness indicator: how much of the universe is scored + how fresh ──
    _readiness()

    choice = st.radio(
        "View", list(VIEWS.keys()), label_visibility="collapsed", key="_view"
    )
    st.divider()

    # ── Left rail: covered names (the watchlist, reimagined) ──
    st.markdown("**Covered names**")
    add = st.text_input("Add", placeholder="Add ticker…", label_visibility="collapsed").strip().upper()
    if add:
        tracking.track(add)
        _open_coverage(add)
        st.rerun()

    tracked = tracking.list_tracked()
    if tracked:
        from tools.coverage import verdict_from_card

        _REC_CHIP = {"BUY": "🟢", "HOLD": "🟡", "SELL": "🔴"}
        for stock in tracked:
            card = tracking.latest_card(stock.ticker)
            if card:
                rec, comp = verdict_from_card(card)
                label = f"{_REC_CHIP.get(rec, '⚪')} {stock.ticker}  ·  {rec} {comp}"
            else:
                label = f"⚪ {stock.ticker}"
            if st.button(label, key=f"rail_{stock.ticker}", use_container_width=True):
                _open_coverage(stock.ticker)
                st.rerun()
    else:
        st.caption("No covered names yet. Add one above.")

    st.divider()
    st.caption("Data: FMP / yfinance + Claude (Anthropic API or Bedrock)")

view = VIEWS[choice]

if view == "watchlist":
    watchlist.render()
elif view == "coverage":
    coverage.render()
elif view == "sector":
    sector_explorer.render()
elif view == "scan":
    scan.render()
elif view == "chat":
    chat.render()
