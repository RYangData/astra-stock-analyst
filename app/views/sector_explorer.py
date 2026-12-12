"""Sector Analysis page — hierarchical drill-down, linked to Coverage.

Starts at a root sector (AI) and drills down through subsectors →
sub-subsectors → … → leaf nodes of stocks. Breadcrumb navigation; each
non-leaf node lists its children (click to drill); each leaf lists its member
stocks (click → that stock's Coverage page). The current node's full
constituent set can be screened on live fundamentals on demand.

Reads the persisted tree via tools.taxonomy.load_tree. If the taxonomy hasn't
been generated yet, shows guidance instead of erroring.
"""

from __future__ import annotations

import streamlit as st

from models.schemas import SectorNode
from tools import sector_agg, taxonomy, tracking

# Buy/Hold/Sell -> Streamlit colored-badge palette.
_REC_BADGE = {"BUY": "green", "HOLD": "orange", "SELL": "red", "n/a": "gray"}


@st.cache_data(ttl=600, show_spinner=False)
def _aggregates(root_name: str, path_key: str):
    """Aggregate the current node + its children (cached; keyed by node path)."""
    root = taxonomy.load_tree(root_name)
    node = taxonomy.find_node(root, path_key.split("/")) or root
    return sector_agg.aggregate_children(node)


@st.cache_data(ttl=600, show_spinner=False)
def _member_scores(root_name: str, path_key: str):
    root = taxonomy.load_tree(root_name)
    node = taxonomy.find_node(root, path_key.split("/")) or root
    return sector_agg.member_scores(node)


def _chip_md(rec: str, composite) -> str:
    color = _REC_BADGE.get(rec, "gray")
    val = f" {composite}" if composite is not None else ""
    return f":{color}-badge[{rec}{val}]"


def _tilt_md(tilt: float | None) -> str:
    """Valuation tilt vs the AI universe — the 'underpriced' signal."""
    if tilt is None:
        return ""
    if tilt <= -10:
        return f":green-badge[cheap {tilt:.0f}% vs universe]"
    if tilt >= 10:
        return f":red-badge[rich +{tilt:.0f}% vs universe]"
    return f":gray-badge[in-line {tilt:+.0f}%]"


def _dist_bar(ag) -> str:
    """Compact BUY/HOLD/SELL distribution as colored squares + counts."""
    if not ag or ag.scored == 0:
        return ""
    return (
        f":green-badge[▲ {ag.buy} buy] :orange-badge[● {ag.hold} hold] "
        f":red-badge[▼ {ag.sell} sell]"
    )


def _num(v, suffix="") -> str:
    return f"{v:.1f}{suffix}" if isinstance(v, (int, float)) else "—"


def _agg_badge(ag) -> None:
    """Richer colour badge for a child card: rating, distribution, key medians."""
    if not ag or ag.avg_composite is None:
        st.markdown(":gray-badge[no scores]")
        st.caption("not scored yet")
        return
    st.markdown(_chip_md(ag.recommendation, round(ag.avg_composite)))
    # BUY/HOLD/SELL split + valuation tilt chip.
    st.markdown(_dist_bar(ag))
    bits = []
    if ag.med_fwd_pe is not None:
        bits.append(f"FwdP/E {ag.med_fwd_pe:.0f}")
    if ag.med_growth is not None:
        bits.append(f"growth {ag.med_growth:+.0f}%")
    if ag.avg_margin is not None:
        bits.append(f"margin {ag.avg_margin:.0f}%")
    tilt = _tilt_md(ag.valuation_tilt)
    st.caption(f"{ag.coverage_pct}% scored" + (("  ·  " + " · ".join(bits)) if bits else ""))
    if tilt:
        st.markdown(tilt)


def _agg_header(node: SectorNode, ag) -> None:
    """Rich aggregate strip for the current node — multiple metrics + colour."""
    if ag.avg_composite is None:
        st.info("No scored constituents yet — hit ↻ Refresh scores or wait for the hourly job.")
        return
    # Row 1: headline call, valuation tilt, coverage.
    c = st.columns(4)
    c[0].metric("Avg buy-potential", f"{ag.avg_composite:.0f}/100", ag.recommendation)
    tilt = "—" if ag.valuation_tilt is None else f"{ag.valuation_tilt:+.0f}%"
    c[1].metric("Valuation vs universe", tilt,
                "cheaper" if (ag.valuation_tilt or 0) < 0 else "richer",
                delta_color="inverse")
    c[2].metric("% rated BUY", f"{ag.bullishness_pct}%")
    c[3].metric("Coverage", f"{ag.scored}/{ag.total}", f"{ag.coverage_pct}%")
    # Row 2: fundamental group medians.
    f = st.columns(4)
    f[0].metric("Median P/E", _num(ag.med_pe))
    f[1].metric("Median Fwd P/E", _num(ag.med_fwd_pe))
    f[2].metric("Median rev growth", _num(ag.med_growth, "%"))
    f[3].metric("Median op margin", _num(ag.avg_margin, "%"))
    # Distribution + tilt chips.
    st.markdown(_dist_bar(ag) + ("  " + _tilt_md(ag.valuation_tilt) if ag.valuation_tilt is not None else ""))


def _refresh_node(node: SectorNode) -> None:
    """Re-score this node's constituents into the cache (on-demand 'update')."""
    from agent.refresh_scores import run as refresh_run

    tickers = [s.ticker for s in node.all_stocks]
    with st.spinner(f"Scoring {len(tickers)} names…"):
        refresh_run("sector", "/".join(node.path))
    st.toast(f"Refreshed {len(tickers)} scores")


def _open_coverage(ticker: str, *, from_path: list[str] | None = None) -> None:
    st.session_state["coverage_ticker"] = ticker.upper()
    st.session_state["_pending_view"] = "📋 Coverage"
    # Remember where we came from so Coverage can offer "← Back to sector".
    if from_path:
        st.session_state["coverage_back"] = {"view": "🏭 Sector Analysis", "path": from_path}
    st.rerun()


def _drill(path: list[str]) -> None:
    st.session_state["sector_path"] = path
    st.rerun()


def _breadcrumb(root: SectorNode, path: list[str]) -> None:
    cols = st.columns(len(path) + 1)
    for i in range(len(path)):
        crumb = path[: i + 1]
        label = path[i] if i else f"🌐 {path[i]}"
        if cols[i].button(label, key="crumb_" + "_".join(crumb)):
            _drill(crumb)
    cols[-1].caption("")


def render() -> None:
    st.title("🏭 Sector Analysis")

    roots = taxonomy.available_roots()
    if not roots:
        st.warning(
            "No sector taxonomy generated yet. The AI taxonomy is produced by the discovery "
            "workflow (team of agents). Once it finishes, `data/taxonomy/ai.json` appears and this "
            "page populates automatically."
        )
        return

    # Root selector (AI today; more roots later).
    root_name = st.selectbox("Sector", roots, index=0)
    root = taxonomy.load_tree(root_name)
    if root is None:
        st.error(f"Could not load taxonomy for {root_name}.")
        return

    # Current position in the tree.
    path = st.session_state.get("sector_path") or [root.name]
    if path[0] != root.name:  # switched root
        path = [root.name]
    node = taxonomy.find_node(root, path) or root
    path = node.path

    _breadcrumb(root, path)
    st.caption(
        f"{root.leaf_count} leaf sub-sectors · {len(root.all_stocks)} stocks across {root.name}"
    )

    # Aggregate this node + its children in one cached pass.
    aggs = _aggregates(root_name, "/".join(path))
    self_agg = aggs.get(node.name)
    if self_agg:
        _agg_header(node, self_agg)
    if node.description:
        st.info(node.description)

    # Refresh control — re-score this node's constituents into the cache.
    rc1, rc2 = st.columns([1, 3])
    with rc1:
        if st.button("↻ Refresh scores", use_container_width=True):
            _refresh_node(node)
            _aggregates.clear()
            st.rerun()
    rc2.caption(
        "Colours reflect cached buy-potential. Run `agent/refresh_scores.py --all` (hourly via "
        "launchd) to keep the whole map live."
    )
    st.divider()

    if not node.is_leaf:
        # ── Drill-down: child nodes as colour-coded cards ──
        st.markdown(f"### {node.name} — {len(node.children)} sub-sectors")
        # Sort children by buy-potential so the strongest sectors rise to the top.
        children = sorted(
            node.children,
            key=lambda c: (aggs.get(c.name).avg_composite or -1) if aggs.get(c.name) else -1,
            reverse=True,
        )
        for child in children:
            ag = aggs.get(child.name)
            depth_label = "leaf" if child.is_leaf else f"{len(child.children)} sub-sectors"
            c0, c1, c2 = st.columns([1.4, 4.6, 1])
            with c0:
                _agg_badge(ag)
            with c1:
                st.markdown(f"**{child.name}**  ·  _{depth_label}_  ·  {len(child.all_stocks)} stocks")
                preview = ", ".join(s.ticker for s in child.all_stocks[:8])
                if preview:
                    st.caption(f"e.g. {preview}")
            with c2:
                if st.button("Drill in →", key="drill_" + "_".join(child.path)):
                    _drill(child.path)
        st.divider()

    # ── Constituents at this node — colour-coded by cached buy-potential ──
    stocks = node.stocks if node.is_leaf else node.all_stocks
    st.markdown(f"### Constituents ({len(stocks)} stocks)")
    cached = _member_scores(root_name, "/".join(path))

    # Sort constituents by cached composite (scored first, best at top).
    def _rank(s):
        cs = cached.get(s.ticker.upper())
        return cs.composite if cs else -1

    for s in sorted(stocks, key=_rank, reverse=True):
        cs = cached.get(s.ticker.upper())
        c0, c1, c2, c3 = st.columns([1.2, 4, 1, 0.6])
        with c0:
            if cs:
                st.markdown(_chip_md(cs.recommendation, cs.composite))
            else:
                st.markdown(":gray-badge[—]")
        c1.markdown(f"**{s.ticker}** · {s.name}")
        if c2.button("Coverage →", key="cov_" + "_".join(path) + "_" + s.ticker):
            _open_coverage(s.ticker, from_path=path)
        if c3.button("★", key="trk_" + "_".join(path) + "_" + s.ticker):
            tracking.track(s.ticker)
            st.toast(f"Tracking {s.ticker}")
