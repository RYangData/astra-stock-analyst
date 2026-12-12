"""Sector aggregation — pure rollup logic over cached scores (no network)."""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import CachedScore, SectorNode, TaxonomyStock
from tools.sector_agg import aggregate_node


def _cs(ticker, comp, rec, peg=None):
    return CachedScore(
        ticker=ticker, composite=comp, recommendation=rec, peg=peg,
        scored_at=datetime.now(timezone.utc),
    )


def _node():
    leaf1 = SectorNode(
        name="L1", path=["AI", "B", "L1"],
        stocks=[TaxonomyStock(ticker="AAA"), TaxonomyStock(ticker="BBB")],
    )
    leaf2 = SectorNode(
        name="L2", path=["AI", "B", "L2"],
        stocks=[TaxonomyStock(ticker="CCC"), TaxonomyStock(ticker="DDD")],
    )
    return SectorNode(name="B", path=["AI", "B"], children=[leaf1, leaf2])


def test_aggregate_avg_and_band():
    node = _node()
    scores = {
        "AAA": _cs("AAA", 80, "BUY", peg=0.8),
        "BBB": _cs("BBB", 60, "HOLD", peg=1.2),
        "CCC": _cs("CCC", 90, "BUY", peg=0.5),
        # DDD unscored
    }
    ag = aggregate_node(node, scores, universe_peg=1.0)
    assert ag.scored == 3 and ag.total == 4
    assert ag.coverage_pct == 75
    assert abs(ag.avg_composite - 76.7) < 0.2  # (80+60+90)/3
    assert ag.recommendation == "BUY"  # >=70


def test_valuation_tilt_cheap_vs_universe():
    node = _node()
    # node median PEG = 0.8, universe = 1.6 -> 50% cheaper
    scores = {
        "AAA": _cs("AAA", 70, "BUY", peg=0.8),
        "BBB": _cs("BBB", 70, "BUY", peg=0.8),
    }
    ag = aggregate_node(node, scores, universe_peg=1.6)
    assert ag.valuation_tilt is not None
    assert ag.valuation_tilt < 0  # cheaper than universe


def test_no_scores_yields_na():
    ag = aggregate_node(_node(), {}, universe_peg=1.0)
    assert ag.avg_composite is None
    assert ag.recommendation == "n/a"
    assert ag.scored == 0
    assert ag.coverage_pct == 0


def test_band_thresholds():
    node = SectorNode(name="X", path=["AI", "X"], stocks=[TaxonomyStock(ticker="T")])
    assert aggregate_node(node, {"T": _cs("T", 44, "SELL")}, None).recommendation == "SELL"
    assert aggregate_node(node, {"T": _cs("T", 45, "HOLD")}, None).recommendation == "HOLD"
    assert aggregate_node(node, {"T": _cs("T", 70, "BUY")}, None).recommendation == "BUY"
