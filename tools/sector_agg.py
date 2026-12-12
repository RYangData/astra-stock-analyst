"""Sector aggregates — roll cached buy-potential scores up the taxonomy tree.

For any node, aggregates the cached scores of its constituents into:
  - avg_composite: mean 0-100 buy-potential (drives the BUY/HOLD/SELL colour)
  - recommendation: the band that average falls in
  - valuation_tilt: how cheap the node screens vs the whole AI universe — the
    'underpriced sector' signal (negative = cheaper than the universe median)
  - coverage: how many constituents actually have a cached score (N of M) —
    honesty about partial data
These update whenever agent/refresh_scores.py re-scores constituents.

Pure rollup over the persisted cache + the in-memory tree; no network/LLM.
"""

from __future__ import annotations

from statistics import median

from models.schemas import CachedScore, SectorNode
from store.db import connect
from store.repositories import ScoreCacheRepo


class NodeAggregate:
    """Aggregate buy-potential + valuation tilt + richer metrics for a node."""

    def __init__(
        self,
        avg_composite: float | None,
        recommendation: str,
        valuation_tilt: float | None,
        scored: int,
        total: int,
        buy: int = 0,
        hold: int = 0,
        sell: int = 0,
        med_pe: float | None = None,
        med_fwd_pe: float | None = None,
        med_peg: float | None = None,
        med_growth: float | None = None,
        avg_margin: float | None = None,
    ) -> None:
        self.avg_composite = avg_composite
        self.recommendation = recommendation
        self.valuation_tilt = valuation_tilt  # % vs universe median PEG (neg=cheap)
        self.scored = scored
        self.total = total
        # Distribution of calls across scored constituents.
        self.buy = buy
        self.hold = hold
        self.sell = sell
        # Group medians/averages — the "more metrics" surfaced in the UI.
        self.med_pe = med_pe
        self.med_fwd_pe = med_fwd_pe
        self.med_peg = med_peg
        self.med_growth = med_growth  # revenue growth % (median)
        self.avg_margin = avg_margin  # operating margin % (mean)

    @property
    def coverage_pct(self) -> int:
        return round(100 * self.scored / self.total) if self.total else 0

    @property
    def bullishness_pct(self) -> int:
        """Share of scored names rated BUY — drives a richer colour gradient."""
        return round(100 * self.buy / self.scored) if self.scored else 0


def _band(avg: float | None) -> str:
    if avg is None:
        return "n/a"
    if avg >= 70:
        return "BUY"
    if avg >= 45:
        return "HOLD"
    return "SELL"


def _peg_universe_median(scores: dict[str, CachedScore]) -> float | None:
    pegs = [s.peg for s in scores.values() if s.peg and s.peg > 0]
    return median(pegs) if pegs else None


def load_all_scores() -> dict[str, CachedScore]:
    conn = connect()
    try:
        return ScoreCacheRepo(conn).all_scores()
    finally:
        conn.close()


def cache_status(total_universe: int) -> dict:
    """Readiness snapshot for the UI: how much of the universe is scored + how fresh.

    Returns scored count, coverage %, the most-recent score timestamp, and how
    many scores are 'fresh' (< ~90 min old → within the hourly refresh window).
    """
    from datetime import datetime, timedelta, timezone

    scores = load_all_scores()
    if not scores:
        return {"scored": 0, "total": total_universe, "coverage_pct": 0,
                "latest": None, "fresh": 0, "fresh_pct": 0}
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=90)
    times = [s.scored_at for s in scores.values()]
    fresh = sum(1 for t in times if t >= cutoff)
    return {
        "scored": len(scores),
        "total": total_universe,
        "coverage_pct": round(100 * len(scores) / total_universe) if total_universe else 0,
        "latest": max(times),
        "fresh": fresh,
        "fresh_pct": round(100 * fresh / len(scores)),
    }


def aggregate_node(
    node: SectorNode,
    scores: dict[str, CachedScore],
    universe_peg: float | None,
) -> NodeAggregate:
    """Aggregate one node from a preloaded score map + universe PEG baseline."""
    members = node.all_stocks
    total = len(members)
    have = [scores[s.ticker.upper()] for s in members if s.ticker.upper() in scores]

    if not have:
        return NodeAggregate(None, "n/a", None, 0, total)

    avg = round(sum(s.composite for s in have) / len(have), 1)

    # Valuation tilt: node median PEG vs universe median PEG, as a percentage.
    node_pegs = [s.peg for s in have if s.peg and s.peg > 0]
    tilt = None
    if node_pegs and universe_peg:
        node_med = median(node_pegs)
        tilt = round((node_med / universe_peg - 1) * 100, 1)  # -ve => cheaper

    # Distribution of recommendations + group medians/averages (the richer metrics).
    def _med(vals):
        nums = [v for v in vals if isinstance(v, (int, float))]
        return round(median(nums), 1) if nums else None

    buy = sum(1 for s in have if s.recommendation == "BUY")
    hold = sum(1 for s in have if s.recommendation == "HOLD")
    sell = sum(1 for s in have if s.recommendation == "SELL")

    return NodeAggregate(
        avg, _band(avg), tilt, len(have), total,
        buy=buy, hold=hold, sell=sell,
        med_pe=_med([s.pe for s in have if s.pe and s.pe > 0]),
        med_fwd_pe=_med([s.forward_pe for s in have if s.forward_pe and s.forward_pe > 0]),
        med_peg=_med(node_pegs),
        med_growth=_med([s.rev_growth for s in have]),
        # Median margin — robust to pre-profit outliers that wreck the mean.
        avg_margin=_med([s.op_margin for s in have]),
    )


def aggregate_children(node: SectorNode) -> dict[str, NodeAggregate]:
    """Aggregate every child of `node` (one DB read, shared baseline)."""
    scores = load_all_scores()
    universe_peg = _peg_universe_median(scores)
    out = {node.name: aggregate_node(node, scores, universe_peg)}
    for child in node.children:
        out[child.name] = aggregate_node(child, scores, universe_peg)
    return out


def member_scores(node: SectorNode) -> dict[str, CachedScore]:
    """Cached scores for this node's direct constituents (for leaf stock colour)."""
    scores = load_all_scores()
    return {
        s.ticker.upper(): scores[s.ticker.upper()]
        for s in node.all_stocks
        if s.ticker.upper() in scores
    }
