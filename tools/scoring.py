"""Deterministic scoring — turns a FundamentalSnapshot into a ScoreCard.

Pure function, no I/O, fully testable. The thresholds encode the user's
priorities: P/E + Forward P/E, revenue growth (with operating profit), backlog,
and guidance. Each dimension produces a MetricScore with a color-chip rating.
"""

from __future__ import annotations

from models.schemas import FundamentalSnapshot, MetricScore, ScoreCard

# Rating -> contribution to the 0-100 composite
_RATING_POINTS = {"strong": 100.0, "ok": 60.0, "weak": 20.0, "na": 50.0}

# Composite weights (sum = 1.0)
_WEIGHTS = {"valuation": 0.30, "growth": 0.30, "profitability": 0.25, "momentum": 0.15}


def _score_valuation(s: FundamentalSnapshot) -> MetricScore:
    """P/E, Forward P/E (compression is bullish), and PEG."""
    notes: list[str] = []
    rating = "na"

    # PEG is the cleanest single signal when present.
    if s.peg is not None:
        if s.peg < 1:
            rating = "strong"
        elif s.peg <= 2:
            rating = "ok"
        else:
            rating = "weak"
        notes.append(f"PEG {s.peg:.2f}")
    elif s.forward_pe is not None or s.pe is not None:
        fpe = s.forward_pe
        pe = s.pe
        if fpe is not None and pe is not None:
            # Forward P/E below trailing => earnings expected to grow.
            rating = "ok" if fpe < pe else "weak"
            notes.append(f"P/E {pe:.1f} -> Fwd {fpe:.1f}")
        elif fpe is not None:
            rating = "ok" if fpe < 30 else "weak"
            notes.append(f"Fwd P/E {fpe:.1f}")
        elif pe is not None:
            rating = "ok" if pe < 25 else "weak"
            notes.append(f"P/E {pe:.1f}")

    return MetricScore(name="Valuation", value=s.peg, rating=rating, note=", ".join(notes))


def _score_growth(s: FundamentalSnapshot) -> MetricScore:
    """Revenue growth YoY, with a bonus when forward guidance is strong."""
    g = s.revenue_growth_yoy
    rating = "na"
    notes: list[str] = []
    if g is not None:
        if g >= 20:
            rating = "strong"
        elif g >= 10:
            rating = "ok"
        else:
            rating = "weak"
        notes.append(f"Rev YoY {g:+.1f}%")
    if s.revenue_guidance:
        notes.append(f"guid: {s.revenue_guidance}")
    return MetricScore(name="Growth", value=g, rating=rating, note=", ".join(notes))


def _score_profitability(s: FundamentalSnapshot) -> MetricScore:
    """Operating margin level; backlog reinforces when disclosed."""
    m = s.operating_margin
    rating = "na"
    notes: list[str] = []
    if m is not None:
        if m >= 25:
            rating = "strong"
        elif m >= 10:
            rating = "ok"
        else:
            rating = "weak"
        notes.append(f"Op margin {m:.1f}%")
    if s.backlog:
        notes.append(f"backlog: {s.backlog}")
    return MetricScore(name="Profitability", value=m, rating=rating, note=", ".join(notes))


def _score_momentum(s: FundamentalSnapshot) -> MetricScore:
    """Price vs 50/200-day moving averages."""
    rating = "na"
    notes: list[str] = []
    if s.price is not None and s.ma_50 is not None and s.ma_200 is not None:
        above_50 = s.price > s.ma_50
        above_200 = s.price > s.ma_200
        if above_50 and above_200:
            rating = "strong"
        elif above_50 or above_200:
            rating = "ok"
        else:
            rating = "weak"
        notes.append(f">50d {'▲' if above_50 else '▼'}")
        notes.append(f">200d {'▲' if above_200 else '▼'}")
    if s.rsi_14 is not None:
        notes.append(f"RSI {s.rsi_14:.0f}")
    return MetricScore(name="Momentum", value=s.rsi_14, rating=rating, note=", ".join(notes))


def score_stock(snapshot: FundamentalSnapshot) -> ScoreCard:
    """Compose a ScoreCard from a snapshot. Deterministic; safe on partial data."""
    valuation = _score_valuation(snapshot)
    growth = _score_growth(snapshot)
    profitability = _score_profitability(snapshot)
    momentum = _score_momentum(snapshot)

    composite = (
        _RATING_POINTS[valuation.rating] * _WEIGHTS["valuation"]
        + _RATING_POINTS[growth.rating] * _WEIGHTS["growth"]
        + _RATING_POINTS[profitability.rating] * _WEIGHTS["profitability"]
        + _RATING_POINTS[momentum.rating] * _WEIGHTS["momentum"]
    )
    overall = round(composite)

    if overall >= 70:
        verdict = "bullish"
    elif overall >= 45:
        verdict = "neutral"
    else:
        verdict = "bearish"

    return ScoreCard(
        ticker=snapshot.ticker,
        as_of=snapshot.as_of,
        valuation=valuation,
        growth=growth,
        profitability=profitability,
        momentum=momentum,
        overall=overall,
        verdict=verdict,
    )
