"""Rating engine + valuation reads — pure logic, no network."""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import (
    MetricScore,
    ScoreCard,
    TechnicalSnapshot,
    ValuationReport,
)
from tools.coverage import _recommend
from tools.valuation import _rating_from_reads, _read


def _card(val="ok", growth="ok", prof="ok", mom="ok") -> ScoreCard:
    m = lambda n, r: MetricScore(name=n, rating=r)  # noqa: E731
    return ScoreCard(
        ticker="T",
        as_of=datetime.now(timezone.utc),
        valuation=m("Valuation", val),
        growth=m("Growth", growth),
        profitability=m("Profitability", prof),
        momentum=m("Momentum", mom),
    )


def test_recommend_buy_when_strong():
    val = ValuationReport(ticker="T", as_of=datetime.now(timezone.utc), rating="strong")
    tech = TechnicalSnapshot(ticker="T", as_of=datetime.now(timezone.utc), rating="strong")
    rec, comp, reason = _recommend(_card("strong", "strong", "strong", "strong"), val, tech)
    assert rec == "BUY"
    assert comp >= 70
    assert "composite" in reason


def test_recommend_sell_when_weak():
    val = ValuationReport(ticker="T", as_of=datetime.now(timezone.utc), rating="weak")
    tech = TechnicalSnapshot(ticker="T", as_of=datetime.now(timezone.utc), rating="weak")
    rec, comp, _ = _recommend(_card("weak", "weak", "weak", "weak"), val, tech)
    assert rec == "SELL"
    assert comp < 45


def test_recommend_hold_when_mixed():
    val = ValuationReport(ticker="T", as_of=datetime.now(timezone.utc), rating="weak")
    tech = TechnicalSnapshot(ticker="T", as_of=datetime.now(timezone.utc), rating="strong")
    rec, _, _ = _recommend(_card("weak", "ok", "ok", "ok"), val, tech)
    assert rec == "HOLD"


def test_recommend_without_optional_views():
    # No valuation/technicals -> falls back to scorecard valuation + neutral tech.
    rec, comp, _ = _recommend(_card("ok", "ok", "ok", "ok"), None, None)
    assert rec in ("BUY", "HOLD", "SELL")


def test_valuation_read_directions():
    assert _read(20, 30) == "undervalued"  # cheaper than peers
    assert _read(40, 30) == "overvalued"  # richer
    assert _read(31, 30) == "in line"
    assert _read(None, 30) == "n/a"


def test_valuation_rating_from_reads():
    assert _rating_from_reads(["undervalued", "undervalued", "in line"]) == "strong"
    assert _rating_from_reads(["overvalued", "overvalued"]) == "weak"
    assert _rating_from_reads(["in line", "in line"]) == "ok"
    assert _rating_from_reads(["n/a", "n/a"]) == "na"
