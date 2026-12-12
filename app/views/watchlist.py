"""Watchlist overview — all tracked names side-by-side, sortable, colour-coded.

The home base: every tracked ("covered") name in one table with its canonical
BUY/HOLD/SELL rating, composite + delta-since-last-check, valuation/growth
metrics, and earnings-soon flags. Reads the persisted store + score cache (no
live fetch) so it renders instantly. Row → that name's Coverage page (with a
back link). Add/remove inline.

The daily harness + hourly score refresh keep the underlying data current; this
page just presents it.
"""

from __future__ import annotations

from datetime import timezone
from zoneinfo import ZoneInfo

import streamlit as st

from tools import tracking

_ET = ZoneInfo("America/New_York")
_REC_EMOJI = {"BUY": "🟢 BUY", "HOLD": "🟡 HOLD", "SELL": "🔴 SELL"}

_SORTS = {
    "Buy-potential (high→low)": ("score", False),
    "Biggest gainers (Δ)": ("delta", False),
    "Biggest fallers (Δ)": ("delta", True),
    "Cheapest (Fwd P/E)": ("forward_pe", True),
    "Highest growth": ("rev_growth", False),
    "Ticker (A→Z)": ("ticker", True),
}


def _open_coverage(ticker: str) -> None:
    st.session_state["coverage_ticker"] = ticker.upper()
    st.session_state["_pending_view"] = "📋 Coverage"
    # No back-link here — the rail/watchlist IS home; Coverage's back link is for
    # the sector drill-down. Clear any stale one.
    st.session_state.pop("coverage_back", None)
    st.rerun()


def _delta_str(d) -> str:
    if d is None:
        return "—"
    if d > 0:
        return f"▲ +{d}"
    if d < 0:
        return f"▼ {d}"
    return "•0"


def render() -> None:
    st.title("⭐ Watchlist")

    # ── Add a ticker ──
    a1, a2, a3 = st.columns([3, 1, 1])
    with a1:
        new = st.text_input("Add", placeholder="Add ticker…",
                             label_visibility="collapsed").strip().upper()
    with a2:
        if st.button("★ Track", use_container_width=True) and new:
            tracking.track(new)
            st.toast(f"Tracking {new}")
            st.rerun()
    with a3:
        if st.button("↻ Refresh now", use_container_width=True, type="primary"):
            with st.spinner("Re-scoring tracked names…"):
                from agent.refresh_scores import run as refresh_run

                refresh_run("tracked")
            st.toast("Refreshed")
            st.rerun()

    rows = tracking.watchlist_overview()
    if not rows:
        st.info("No tracked names yet. Add a ticker above, or ★ Track from any coverage page.")
        return

    # ── Summary strip ──
    scored = [r for r in rows if r["score"] is not None]
    buys = sum(1 for r in scored if r["rating"] == "BUY")
    sells = sum(1 for r in scored if r["rating"] == "SELL")
    movers_up = sum(1 for r in scored if (r["delta"] or 0) > 0)
    s = st.columns(4)
    s[0].metric("Tracked", len(rows))
    s[1].metric("Rated BUY", buys)
    s[2].metric("Rated SELL", sells)
    s[3].metric("Up since last check", movers_up)

    # ── Sort control ──
    sort_label = st.selectbox("Sort by", list(_SORTS.keys()))
    key, ascending = _SORTS[sort_label]
    rows.sort(key=lambda r: (r.get(key) is None, r.get(key) if r.get(key) is not None else 0),
              reverse=not ascending)

    st.divider()

    # ── The table (rendered as rows so each ticker is clickable) ──
    head = st.columns([1.3, 1.4, 1, 1, 1, 1, 1.1, 1.4, 0.7])
    for col, label in zip(
        head,
        ["Ticker", "Rating", "Δ", "P/E", "Fwd P/E", "PEG", "Growth", "Earnings", ""],
    ):
        col.markdown(f"**{label}**")

    for r in rows:
        c = st.columns([1.3, 1.4, 1, 1, 1, 1, 1.1, 1.4, 0.7])
        if c[0].button(r["ticker"], key=f"wl_{r['ticker']}", use_container_width=True):
            _open_coverage(r["ticker"])
        rating = r["rating"]
        c[1].markdown(
            _REC_EMOJI.get(rating, "⚪ —") + (f" {r['score']}" if r["score"] is not None else "")
        )
        c[2].markdown(_delta_str(r["delta"]))
        c[3].markdown(_num(r["pe"]))
        c[4].markdown(_num(r["forward_pe"]))
        c[5].markdown(_num(r["peg"]))
        c[6].markdown(_num(r["rev_growth"], "%"))
        c[7].markdown(r["earnings_flag"] or "—")
        if c[8].button("✕", key=f"wlrm_{r['ticker']}", help=f"Untrack {r['ticker']}"):
            tracking.untrack(r["ticker"])
            st.toast(f"Untracked {r['ticker']}")
            st.rerun()

    # ── Freshness footer ──
    updates = [r["last_update"] for r in rows if r["last_update"]]
    if updates:
        latest = max(updates).replace(tzinfo=timezone.utc).astimezone(_ET)
        st.caption(f"Last update: {latest.strftime('%b %d, %H:%M ET')} · "
                   f"auto-refreshes daily (08:57) + hourly scores")
    st.caption("Tip: click a ticker for full coverage. Δ = score change since the prior check.")


def _num(v, suffix="") -> str:
    return f"{v:.1f}{suffix}" if isinstance(v, (int, float)) else "—"
