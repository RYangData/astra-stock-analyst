"""Unified Coverage Page — one name, one scrolling factsheet.

Name-centric (not tool-centric): a sticky verdict header (rating · price ·
1D/1W/1M/YTD/1Y returns · relative strength) over stacked sections — Thesis,
Fundamentals, Valuation & Peers, Technicals, News & Moves, Sector. Peers and
sector members are one click to their own coverage page (via session state).

Backed by tools.coverage.coverage_report (one call). Cached briefly so scrolling
and re-renders don't re-hit the network/LLM.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from models.schemas import CoverageReport
from tools import tracking
from tools.coverage import coverage_report

_ET = ZoneInfo("America/New_York")

_REC_COLOR = {"BUY": "#16a34a", "HOLD": "#d97706", "SELL": "#dc2626"}
_RATING_CHIP = {"strong": "🟢", "ok": "🟡", "weak": "🔴", "na": "⚪"}
_READ_CHIP = {
    "undervalued": "🟢",
    "above peers": "🟢",
    "in line": "🟡",
    "overvalued": "🔴",
    "below peers": "🔴",
    "n/a": "⚪",
}


@st.cache_data(ttl=900, show_spinner=False)
def _load(ticker: str) -> CoverageReport:
    """Build (and persist) a fresh coverage report."""
    return coverage_report(ticker)


@st.cache_data(ttl=900, show_spinner=False)
def _price_history(ticker: str):
    """1y daily closes for charting. Kept OFF the CoverageReport so the cached/
    MCP-serialized object stays lean. Returns a DataFrame or None."""
    import yfinance as yf

    try:
        h = yf.Ticker(ticker.upper()).history(period="1y", interval="1d")
        return h if h is not None and not h.empty else None
    except Exception:  # noqa: BLE001
        return None


def _price_chart(ticker: str, t):
    """Plotly price chart: close + 50/200d MA + 52w band + support/resistance."""
    import plotly.graph_objects as go

    h = _price_history(ticker)
    if h is None:
        return None
    closes = h["Close"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=h.index, y=closes, name="Close", line=dict(color="#2563eb", width=1.6)))
    if len(closes) >= 50:
        fig.add_trace(go.Scatter(x=h.index, y=closes.rolling(50).mean(), name="50d MA",
                                 line=dict(color="#d97706", width=1)))
    if len(closes) >= 200:
        fig.add_trace(go.Scatter(x=h.index, y=closes.rolling(200).mean(), name="200d MA",
                                 line=dict(color="#9333ea", width=1)))
    # 52-week band + support/resistance lines from the technicals snapshot.
    if t and t.low_52w and t.high_52w:
        fig.add_hrect(y0=t.low_52w, y1=t.high_52w, fillcolor="#e5e7eb", opacity=0.18, line_width=0)
    if t and t.support:
        fig.add_hline(y=t.support, line=dict(color="#16a34a", width=1, dash="dot"),
                      annotation_text="support", annotation_position="bottom right")
    if t and t.resistance:
        fig.add_hline(y=t.resistance, line=dict(color="#dc2626", width=1, dash="dot"),
                      annotation_text="resistance", annotation_position="top right")
    fig.update_layout(
        height=300, margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", y=1.02, yanchor="bottom"),
        xaxis=dict(showgrid=False), yaxis=dict(side="right"),
    )
    return fig


def _goto(ticker: str) -> None:
    """Navigate the coverage page to another ticker (peer/sector click)."""
    st.session_state["coverage_ticker"] = ticker.upper()
    st.rerun()


def _fmt(v, suffix="", pct=False) -> str:
    if v is None:
        return "—"
    if pct:
        return f"{v:+.1f}%"
    return f"{v:.1f}{suffix}" if isinstance(v, float) else f"{v}{suffix}"


def _ret(label: str, v: float | None) -> str:
    if v is None:
        return f"{label} —"
    arrow = "▲" if v > 0 else ("▼" if v < 0 else "•")
    return f"{label} {arrow}{abs(v):.1f}%"


def render() -> None:
    # "← Back" — if we arrived here from the sector drill-down, offer a return
    # to exactly that node's constituents (set by sector_explorer._open_coverage).
    back = st.session_state.get("coverage_back")
    if back:
        crumb = back["path"][-1] if back.get("path") else "sector"
        if st.button(f"← Back to {crumb}", key="cov_back"):
            st.session_state["sector_path"] = back["path"]
            st.session_state["_pending_view"] = back["view"]
            st.session_state.pop("coverage_back", None)
            st.rerun()

    # Ticker comes from session (set by left rail, scan, or a peer click).
    default = st.session_state.get("coverage_ticker", "NVDA")
    c_in, c_btn, c_track, c_ref = st.columns([4, 1, 1, 1])
    with c_in:
        ticker = st.text_input("Ticker", value=default, label_visibility="collapsed").strip().upper()
    with c_btn:
        go = st.button("Open", type="primary", use_container_width=True)
    with c_track:
        if st.button("★ Track", use_container_width=True) and ticker:
            tracking.track(ticker)
            st.toast(f"Tracking {ticker}")
    refresh = False
    with c_ref:
        if st.button("↻ Refresh", use_container_width=True, help="Rebuild with live data"):
            refresh = True
            _load.clear()

    if go:
        st.session_state["coverage_ticker"] = ticker
        st.session_state.pop("coverage_back", None)  # manual nav clears the back link

    if not ticker:
        st.info("Enter a ticker to open its coverage page.")
        return

    # Load strategy: show the SAVED report instantly if one exists; only rebuild
    # (slow — LLM thesis + peer comps + news) on explicit Refresh or first-ever view.
    from tools.coverage import cached_coverage

    r = None
    if not refresh:
        r = cached_coverage(ticker)
    if r is None:
        try:
            with st.spinner(f"Building coverage for {ticker}…"):
                r = _load(ticker)
        except Exception as e:  # noqa: BLE001
            st.error(f"Could not build coverage for {ticker}: {e}")
            return
    else:
        # Flag if the saved report is more than a day old.
        age_h = (datetime.now(timezone.utc) - r.as_of.replace(tzinfo=timezone.utc)).total_seconds() / 3600
        stale = age_h > 24
        saved_et = r.as_of.replace(tzinfo=timezone.utc).astimezone(_ET)
        banner = (f"📁 Showing saved coverage from {saved_et.strftime('%b %d, %H:%M ET')} — "
                  f"hit ↻ Refresh for live data.")
        (st.warning if stale else st.caption)(banner)

    _header(r)
    st.divider()
    _thesis(r)
    col_l, col_r = st.columns(2)
    with col_l:
        _fundamentals(r)
        _technicals(r)
    with col_r:
        _valuation(r)
        _news(r)
    st.divider()

    # ── Tactical coverage (merged-in TickZen panels) ──
    # Build live when the user refreshed (or it's already cached in-session);
    # otherwise offer it on demand so the saved-coverage load stays instant.
    if refresh or st.session_state.get(f"_tac_open_{ticker}"):
        st.session_state[f"_tac_open_{ticker}"] = True
        _tactical_sections(ticker)
    else:
        st.markdown("### 🎯 Tactical & Strategy")
        if st.button("Load tactical & strategy (signal, tail-risk, entry/target/stop)",
                     key=f"tac_load_{ticker}"):
            st.session_state[f"_tac_open_{ticker}"] = True
            st.rerun()

    st.divider()
    _sector(r)


def _tactical_sections(ticker: str) -> None:
    """Render the short-term tactical + long-term strategy panels (best-effort)."""
    from app.views import tactical_view

    try:
        with st.spinner("Building tactical guidance…"):
            tr = tactical_view._load(ticker)
    except Exception:  # noqa: BLE001 - tactical is additive; never break coverage
        return
    st.markdown("### 🎯 Tactical & Strategy")
    # Checklist row up top, then the two side-by-side guidance panels.
    chk = " ".join(
        f"{'🟢' if c.passed else '🔴'} {c.label}" for c in tr.checklist
    )
    if chk:
        st.caption(chk)
    tcol, lcol = st.columns(2)
    with tcol:
        tactical_view.panel_tactical(tr)
    with lcol:
        tactical_view.panel_long_term(tr)


# ── Sections ────────────────────────────────────────────────────────────────
def _header(r: CoverageReport) -> None:
    color = _REC_COLOR.get(r.recommendation, "#6b7280")
    left, right = st.columns([1, 3])
    with left:
        st.markdown(
            f"<div style='background:{color};color:white;border-radius:12px;padding:16px;"
            f"text-align:center'><div style='font-size:13px;opacity:.85'>RATING</div>"
            f"<div style='font-size:32px;font-weight:800'>{r.recommendation}</div>"
            f"<div style='font-size:20px'>{r.composite}/100</div></div>",
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(f"### {r.ticker} · {r.name or ''}")
        # Prominent today's price + 1D move, colour-coded green/red.
        rb = r.returns
        if r.price is not None:
            d1 = rb.d1
            move_color = "#16a34a" if (d1 or 0) > 0 else ("#dc2626" if (d1 or 0) < 0 else "#6b7280")
            arrow = "▲" if (d1 or 0) > 0 else ("▼" if (d1 or 0) < 0 else "■")
            move = f"{arrow} {abs(d1):.2f}% today" if d1 is not None else ""
            st.markdown(
                f"<span style='font-size:30px;font-weight:800'>${r.price:,.2f}</span>"
                f"&nbsp;&nbsp;<span style='font-size:18px;font-weight:700;color:{move_color}'>"
                f"{move}</span>",
                unsafe_allow_html=True,
            )
        # Freshness: when was this built? (data may be cached/delayed)
        as_of_et = r.as_of.replace(tzinfo=timezone.utc).astimezone(_ET) if r.as_of else None
        stamp = as_of_et.strftime("%b %d, %H:%M ET") if as_of_et else "—"
        st.caption(
            f"{r.sector or '—'}  ·  {r.rating_reason}  ·  _as of {stamp} · may be delayed_"
        )
        st.markdown(
            "  ".join(
                [
                    _ret("1D", rb.d1),
                    _ret("1W", rb.w1),
                    _ret("1M", rb.m1),
                    _ret("YTD", rb.ytd),
                    _ret("1Y", rb.y1),
                ]
            )
        )
        if r.technicals and (
            r.technicals.rs_vs_sector is not None or r.technicals.rs_vs_market is not None
        ):
            t = r.technicals
            st.caption(
                f"Relative strength — vs sector ({t.sector_etf or '—'}): "
                f"{_fmt(t.rs_vs_sector, pct=True)}  ·  vs S&P: {_fmt(t.rs_vs_market, pct=True)}"
            )
    # Pillar chips
    sc = r.scorecard
    chips = st.columns(4)
    chips[0].metric("Valuation", (r.valuation.rating if r.valuation else sc.valuation.rating))
    chips[1].metric("Quality", sc.profitability.rating)
    chips[2].metric("Growth", sc.growth.rating)
    chips[3].metric("Technicals", (r.technicals.rating if r.technicals else "na"))


def _thesis(r: CoverageReport) -> None:
    if r.thesis:
        st.markdown("#### 📌 Thesis  &nbsp; :gray-badge[🤖 AI-generated narrative]")
        with st.container(border=True):
            st.markdown(r.thesis)


def _fundamentals(r: CoverageReport) -> None:
    f = r.fundamentals
    st.markdown("#### 📊 Fundamentals")
    rows = {
        "P/E": f.pe,
        "Forward P/E": f.forward_pe,
        "PEG": f.peg,
        "EPS": f.eps,
        "Revenue growth YoY %": f.revenue_growth_yoy,
        "Operating margin %": f.operating_margin,
        "Next earnings": f.next_earnings_date,
    }
    st.dataframe(
        pd.DataFrame([{"Metric": k, "Value": v if v is not None else "—"} for k, v in rows.items()]),
        hide_index=True,
        use_container_width=True,
    )
    if f.backlog or f.revenue_guidance:
        if f.backlog:
            st.caption(f"🤖 Backlog: {f.backlog}")
        if f.revenue_guidance:
            st.caption(f"🤖 Guidance: {f.revenue_guidance}")
        # Provenance for LLM-sourced soft fields (CLAUDE.md hard rule).
        if f.sources:
            with st.popover("Sources"):
                for src in f.sources:
                    st.markdown(f"- {src}")
        else:
            st.caption("⚠️ No citations for soft fields — verify before relying.")


def _valuation(r: CoverageReport) -> None:
    st.markdown("#### ⚖️ Valuation & Peers (relative)")
    if not r.valuation or not r.valuation.metrics:
        st.write("No relative-valuation data.")
        return
    v = r.valuation
    st.caption(f"{v.industry} · {_RATING_CHIP.get(v.rating)} {v.summary}")
    cols_have_hist = any(m.hist_avg is not None for m in v.metrics)
    rows = []
    for m in v.metrics:
        row = {
            "Metric": m.name,
            "Target": _fmt(m.target),
            "Peer med": _fmt(m.peer_median),
            "Read": f"{_READ_CHIP.get(m.read, '⚪')} {m.read}",
        }
        if cols_have_hist:  # only show own-history when we actually have it
            row["5y avg"] = _fmt(m.hist_avg)
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    if v.peers:
        st.caption("Peers (click to open):")
        cols = st.columns(min(len(v.peers), 6))
        for i, p in enumerate(v.peers[:6]):
            if cols[i].button(p, key=f"peer_{p}"):
                _goto(p)


def _technicals(r: CoverageReport) -> None:
    st.markdown("#### 📈 Technicals")
    t = r.technicals
    if not t:
        st.write("No technical data.")
        return
    # Price chart first — the chartless table was every expert's "toy" tell.
    fig = _price_chart(r.ticker, t)
    if fig is not None:
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    st.caption(f"{_RATING_CHIP.get(t.rating)} {t.summary}")
    # Signal badges (overbought/oversold/golden-cross) — computed, never shown before.
    if t.signals:
        st.markdown(" ".join(f":orange-badge[{s}]" for s in t.signals))
    above50 = "✓ above" if t.above_50 else ("✗ below" if t.above_50 is False else "—")
    above200 = "✓ above" if t.above_200 else ("✗ below" if t.above_200 is False else "—")
    rows = {
        "Trend": t.trend + (" (golden cross)" if t.golden_cross else (" (death cross)" if t.death_cross else "")),
        "Price vs 50d": f"{above50}  ({_fmt(t.ma_50)})",
        "Price vs 200d": f"{above200}  ({_fmt(t.ma_200)})",
        "RSI (14)": _fmt(t.rsi_14),
        "MACD hist": _fmt(t.macd_hist),
        "Support / Resist": f"{_fmt(t.support)} / {_fmt(t.resistance)}",
        "52w range": f"{_fmt(t.low_52w)} – {_fmt(t.high_52w)}",
    }
    st.dataframe(
        pd.DataFrame([{"Signal": k, "Value": v} for k, v in rows.items()]),
        hide_index=True,
        use_container_width=True,
    )


def _news(r: CoverageReport) -> None:
    st.markdown("#### 📰 News & Moves")
    n = r.news
    if not n:
        st.write("No news data.")
        return
    # Move table: window, return, and volume-vs-average (was computed, never shown).
    if n.moves:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Window": m.window,
                        "Move": _fmt(m.pct_change, pct=True),
                        "Vol ×avg": (f"{m.volume_vs_avg:.1f}×" if m.volume_vs_avg else "—"),
                    }
                    for m in n.moves
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
    if n.summary:
        st.markdown(":gray-badge[🤖 AI move attribution]")
        st.caption(n.summary)
    for h in n.headlines[:5]:
        if h.link:
            st.markdown(f"- [{h.title}]({h.link}) · _{h.publisher}_")
        else:
            st.markdown(f"- {h.title} · _{h.publisher}_")


def _sector(r: CoverageReport) -> None:
    st.markdown(f"#### 🏭 Sector — {r.sector or '—'}")
    s = r.sector_view
    if not s or not s.members:
        st.write("No sector data.")
        return
    etf_line = (
        f"{s.etf} 1W {_fmt(s.etf_change_1w, pct=True)}" if s.etf and s.etf_change_1w is not None
        else (s.etf or "")
    )
    # Rank + cheap/dear screens (computed, previously buried in the summary only).
    rank_txt = f"#{s.target_rank}/{len(s.members)}" if s.target_rank else "—"
    mc1, mc2, mc3 = st.columns(3)
    mc1.metric(f"{r.ticker} rank in sector", rank_txt)
    mc2.metric("Cheapest", ", ".join(s.cheapest) or "—")
    mc3.metric("Dearest", ", ".join(s.dearest) or "—")
    if etf_line:
        st.caption(etf_line)
    rows = [
        {
            "Rank": i + 1,
            "Ticker": m.ticker,
            "Score": m.overall,
            "P/E": _fmt(m.pe),
            "Fwd P/E": _fmt(m.forward_pe),
            "PEG": _fmt(m.peg),
            "Rev growth %": _fmt(m.revenue_growth_yoy),
        }
        for i, m in enumerate(s.members)
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Open a sector member:")
    cols = st.columns(min(len(s.members), 8))
    for i, m in enumerate(s.members[:8]):
        if cols[i].button(m.ticker, key=f"sect_{m.ticker}"):
            _goto(m.ticker)

    # Link into the full hierarchical Sector Analysis explorer, positioned at the
    # node that contains this ticker if the taxonomy is available.
    _explore_link(r.ticker)


def _explore_link(ticker: str) -> None:
    from tools import taxonomy

    root = taxonomy.load_tree("AI")
    if root is None:
        return
    target_path = None
    stack = [root]
    while stack:
        node = stack.pop()
        if any(stk.ticker.upper() == ticker.upper() for stk in node.stocks):
            target_path = node.path
            break
        stack.extend(node.children)
    if st.button("🏭 Explore full AI sector map", key=f"explore_{ticker}"):
        st.session_state["sector_path"] = target_path or ["AI"]
        st.session_state["_pending_view"] = "🏭 Sector Analysis"
        st.rerun()
