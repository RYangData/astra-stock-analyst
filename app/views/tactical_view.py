"""Tactical coverage screen — TickZen-style composite + checklist + guidance.

Three panels: (1) composite score gauge + market-trend checklist, (2) short-term
tactical guidance (signal, tail-risk shock grid, regime, options flow, ATR-based
entry/target/stop), (3) long-term investment strategy. Backed by
tools.tactical.tactical_report (one call, cached).
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from models.schemas import TacticalReport
from tools.tactical import tactical_report

_SETUP_COLOR = {"BULLISH SETUP": "#16a34a", "NEUTRAL": "#d97706", "BEARISH SETUP": "#dc2626"}
_GREEN = "#16a34a"
_RED = "#dc2626"


@st.cache_data(ttl=900, show_spinner=False)
def _load(ticker: str) -> TacticalReport:
    return tactical_report(ticker)


def _setup_pill(label: str) -> str:
    color = {"BULLISH SETUP": "green", "NEUTRAL": "orange", "BEARISH SETUP": "red"}.get(label, "gray")
    return f":{color}-badge[{label}]"


def _score_donut(score: int, setup: str) -> go.Figure:
    color = _SETUP_COLOR.get(setup, "#6b7280")
    fig = go.Figure(go.Pie(
        values=[score, 100 - score], hole=0.72, sort=False, direction="clockwise",
        marker=dict(colors=[color, "#eef2f5"]), textinfo="none",
        hoverinfo="skip", showlegend=False,
    ))
    fig.add_annotation(text=f"<b>{score}</b><br><span style='font-size:12px'>/100</span>",
                       x=0.5, y=0.5, showarrow=False, font=dict(size=30))
    fig.update_layout(height=190, margin=dict(l=0, r=0, t=0, b=0))
    return fig


def render() -> None:
    default = st.session_state.get("tactical_ticker") or st.session_state.get("coverage_ticker", "IBM")
    c1, c2 = st.columns([4, 1])
    with c1:
        ticker = st.text_input("Ticker", value=default, label_visibility="collapsed").strip().upper()
    with c2:
        if st.button("Open", type="primary", use_container_width=True):
            st.session_state["tactical_ticker"] = ticker
    if not ticker:
        st.info("Enter a ticker for its tactical coverage.")
        return

    try:
        with st.spinner(f"Building tactical coverage for {ticker}…"):
            r = _load(ticker)
    except Exception as e:  # noqa: BLE001
        st.error(f"Could not build tactical coverage for {ticker}: {e}")
        return

    _panel_score(r)
    st.write("")
    left, right = st.columns(2)
    with left:
        panel_tactical(r)
    with right:
        panel_long_term(r)


# ── Panel 1: composite + checklist ──────────────────────────────────────────
def _panel_score(r: TacticalReport) -> None:
    with st.container(border=True):
        head, pill = st.columns([4, 1])
        head.markdown(f"#### {r.ticker} Composite Score & Technical Checklist")
        pill.markdown(_setup_pill(r.setup_label))

        gauge_col, list_col = st.columns([1, 3])
        with gauge_col:
            st.caption(f"TACTICAL SCORE ({r.ticker})")
            st.plotly_chart(_score_donut(r.composite, r.setup_label),
                            use_container_width=True, config={"displayModeBar": False})
            st.markdown(_setup_pill(r.setup_label))
        with list_col:
            st.markdown("**MARKET TREND CHECKLIST**")
            # Two columns of checklist items, like the screen.
            mid = (len(r.checklist) + 1) // 2
            cc = st.columns(2)
            for i, item in enumerate(r.checklist):
                dot = "🟢" if item.passed else "🔴"
                cc[0 if i < mid else 1].markdown(f"{dot} {item.label}")
        st.caption("Scorecard Analysis")


# ── Panel 2: short-term tactical guidance ───────────────────────────────────
def panel_tactical(r: TacticalReport) -> None:
    t = r.tactical
    with st.container(border=True):
        head, pill = st.columns([3, 1])
        head.markdown("#### Short-Term Tactical Guidance")
        pill.markdown(_setup_pill(t.setup_label))

        icon = "✅" if t.signal_ready else "❌"
        st.markdown(f"**Current signal status:**  {icon} {t.signal_status}")

        # Tail-risk gating + shock grid
        gate = ":green-badge[✅ Passed]" if t.tail_risk_passed else ":red-badge[⚠ Breached]"
        st.markdown(
            f"**Tail-risk gating:** {gate} — simulated drawdowns under macro shocks are "
            f"{'within' if t.tail_risk_passed else 'beyond'} the {t.tail_risk_threshold:.1f}% "
            f"safety threshold."
        )
        if t.shocks:
            sc = st.columns(len(t.shocks))
            for col, s in zip(sc, t.shocks):
                col.markdown(
                    f"<div style='border:1px solid #e5e7eb;border-radius:8px;padding:8px;"
                    f"text-align:center'><div style='font-size:11px;color:#6b7280'>{s.name}</div>"
                    f"<div style='color:{_RED};font-weight:700'>{s.asset_move:.1f}% asset</div>"
                    f"<div style='font-size:11px;color:#6b7280'>({s.port_impact:.2f}% port impact)"
                    f"</div></div>",
                    unsafe_allow_html=True,
                )
        st.divider()

        _kv("Market regime", t.market_regime)
        _kv("Options flow bias", t.options_flow)
        _kv("Entry price", _price_method(t.entry_price, t.entry_method))
        _kv("Target price", _price_method(t.target_price, t.target_method))
        _kv("Stop loss", _price_method(t.stop_loss, t.stop_method))
        if t.volatility_note:
            st.markdown(f"**Volatility note:**  \n{t.volatility_note}")
        st.caption("Tactical Guidance")


# ── Panel 3: long-term strategy ─────────────────────────────────────────────
def panel_long_term(r: TacticalReport) -> None:
    lt = r.long_term
    with st.container(border=True):
        head, pill = st.columns([3, 1.4])
        head.markdown("#### Long-Term Investment Strategy")
        stance_color = ("green" if "ccumulat" in lt.stance.lower() else
                        ("red" if "trim" in lt.stance.lower() or "avoid" in lt.stance.lower()
                         else "orange"))
        pill.markdown(f":{stance_color}-badge[{lt.stance.upper()}]")

        st.write(lt.narrative or "Long-term data unavailable.")

        # Quality metric chips
        chips = st.columns(4)
        chips[0].metric("Fair value", f"${lt.fair_value:,.2f}" if lt.fair_value else "—")
        chips[1].metric("Disc/Prem", f"{lt.discount_pct:+.1f}%" if lt.discount_pct is not None else "—")
        chips[2].metric("ROE", f"{lt.roe:.1f}%" if lt.roe is not None else "—")
        chips[3].metric("Analyst target", f"${lt.analyst_target:,.0f}" if lt.analyst_target else "—",
                        f"{lt.analyst_upside_pct:+.1f}%" if lt.analyst_upside_pct is not None else None)
        st.caption("Thesis Drivers: peer competitive matrices, margin-of-safety calculations, and "
                   "institutional factor loads. Long-Term Thesis.")


def _kv(label: str, value: str) -> None:
    a, b = st.columns([1, 2.4])
    a.markdown(f"<span style='color:#6b7280;font-size:13px'>{label.upper()}</span>",
               unsafe_allow_html=True)
    b.markdown(value)


def _price_method(price, method) -> str:
    if price is None:
        return "—"
    return f"**${price:,.2f}**  ·  _{method}_"
