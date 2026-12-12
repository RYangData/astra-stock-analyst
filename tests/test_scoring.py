"""Scoring is deterministic given a snapshot — no network, no LLM."""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import FundamentalSnapshot
from tools.scoring import score_stock


def _snap(**kw) -> FundamentalSnapshot:
    base = dict(ticker="TEST", as_of=datetime.now(timezone.utc))
    base.update(kw)
    return FundamentalSnapshot(**base)


def test_strong_growth_company_is_bullish():
    snap = _snap(
        price=100.0,
        pe=45.0,
        forward_pe=32.0,
        peg=0.9,
        revenue_growth_yoy=94.0,
        operating_margin=62.0,
        ma_50=90.0,
        ma_200=70.0,
        rsi_14=61.0,
    )
    card = score_stock(snap)
    assert card.valuation.rating == "strong"  # PEG < 1
    assert card.growth.rating == "strong"  # >= 20%
    assert card.profitability.rating == "strong"  # >= 25%
    assert card.momentum.rating == "strong"  # above both MAs
    assert card.overall >= 90
    assert card.verdict == "bullish"


def test_weak_company_is_bearish():
    snap = _snap(
        price=50.0,
        pe=80.0,
        forward_pe=95.0,  # forward > trailing => weak
        peg=4.0,  # > 2 => weak
        revenue_growth_yoy=3.0,  # < 10 => weak
        operating_margin=5.0,  # < 10 => weak
        ma_50=60.0,
        ma_200=70.0,  # below both => weak
        rsi_14=35.0,
    )
    card = score_stock(snap)
    assert card.valuation.rating == "weak"
    assert card.growth.rating == "weak"
    assert card.profitability.rating == "weak"
    assert card.momentum.rating == "weak"
    assert card.verdict == "bearish"


def test_partial_data_does_not_crash():
    card = score_stock(_snap())  # all None
    assert card.overall == 50  # all "na" -> neutral midpoint
    assert card.verdict == "neutral"
    assert all(d.rating == "na" for d in card.dimensions)


def test_forward_pe_compression_beats_expansion():
    compressing = score_stock(_snap(pe=40.0, forward_pe=30.0))
    expanding = score_stock(_snap(pe=30.0, forward_pe=40.0))
    assert compressing.valuation.rating == "ok"
    assert expanding.valuation.rating == "weak"


def test_guidance_and_backlog_appear_in_notes():
    snap = _snap(
        revenue_growth_yoy=25.0,
        revenue_guidance="+70-80%",
        operating_margin=30.0,
        backlog="$40B+ data-center",
    )
    card = score_stock(snap)
    assert "guid: +70-80%" in card.growth.note
    assert "backlog: $40B+ data-center" in card.profitability.note
