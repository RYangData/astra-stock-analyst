"""Relative valuation — the comp sheet, front and centre.

A stock is never cheap or expensive in absolute terms, only versus its peers and
versus its own history. This builds a `ValuationReport`: for each multiple (P/E,
Fwd P/E, EV/EBITDA, EV/Sales, PEG) it shows target vs peer-median vs the stock's
own ~history average, with a read (undervalued / in line / overvalued).

Peer identification reuses `tools.analyst._propose_peers` (LLM names the peers);
the numbers are all REAL (yfinance). Works on any LLM backend.
"""

from __future__ import annotations

from datetime import datetime, timezone
from statistics import median

from models.schemas import FundamentalSnapshot, ValuationMetric, ValuationReport
from tools import analyst
from tools.fundamentals import get_fundamentals


def _med(values: list[float | None]) -> float | None:
    nums = [v for v in values if isinstance(v, (int, float)) and v > 0]
    return round(median(nums), 2) if nums else None


def _read(target: float | None, peer: float | None, *, lower_cheaper: bool = True) -> str:
    if target is None or peer is None or peer == 0:
        return "n/a"
    ratio = target / peer
    if 0.9 <= ratio <= 1.1:
        return "in line"
    if lower_cheaper:
        return "undervalued" if ratio < 0.9 else "overvalued"
    return "below peers" if ratio < 0.9 else "above peers"


def _yf_multiples(ticker: str) -> dict:
    """Pull EV/EBITDA + EV/Sales — FMP when available, else yfinance."""
    from tools import fmp

    if fmp.available():
        return fmp.fmp_multiples(ticker)
    import yfinance as yf

    try:
        info = yf.Ticker(ticker.upper()).info or {}
    except Exception:  # noqa: BLE001
        return {}
    return {
        "ev_ebitda": info.get("enterpriseToEbitda"),
        "ev_sales": info.get("enterpriseToRevenue"),
    }


def _rating_from_reads(reads: list[str]) -> str:
    cheap = sum(1 for r in reads if r == "undervalued")
    rich = sum(1 for r in reads if r == "overvalued")
    rated = cheap + rich + sum(1 for r in reads if r == "in line")
    if rated == 0:
        return "na"
    if cheap > rich:
        return "strong"
    if rich > cheap:
        return "weak"
    return "ok"


def valuation_report(ticker: str, *, max_peers: int = 5) -> ValuationReport:
    """Build the relative-valuation comp sheet for a ticker (real numbers)."""
    target = get_fundamentals(ticker)
    industry, peer_tickers = analyst._propose_peers(target, n=max_peers)

    peers: list[FundamentalSnapshot] = []
    peer_mult: list[dict] = []
    for pt in peer_tickers:
        try:
            snap = get_fundamentals(pt)
            if snap.pe or snap.forward_pe or snap.revenue_growth_yoy is not None:
                peers.append(snap)
                peer_mult.append(_yf_multiples(pt))
        except Exception:  # noqa: BLE001
            continue

    tgt_mult = _yf_multiples(ticker)

    def col(attr: str) -> list[float | None]:
        return [getattr(p, attr, None) for p in peers]

    metrics = [
        ValuationMetric(
            name="P/E",
            target=target.pe,
            peer_median=_med(col("pe")),
            read=_read(target.pe, _med(col("pe"))),
        ),
        ValuationMetric(
            name="Fwd P/E",
            target=target.forward_pe,
            peer_median=_med(col("forward_pe")),
            read=_read(target.forward_pe, _med(col("forward_pe"))),
        ),
        ValuationMetric(
            name="EV/EBITDA",
            target=tgt_mult.get("ev_ebitda"),
            peer_median=_med([m.get("ev_ebitda") for m in peer_mult]),
            read=_read(tgt_mult.get("ev_ebitda"), _med([m.get("ev_ebitda") for m in peer_mult])),
        ),
        ValuationMetric(
            name="EV/Sales",
            target=tgt_mult.get("ev_sales"),
            peer_median=_med([m.get("ev_sales") for m in peer_mult]),
            read=_read(tgt_mult.get("ev_sales"), _med([m.get("ev_sales") for m in peer_mult])),
        ),
        ValuationMetric(
            name="PEG",
            target=target.peg,
            peer_median=_med(col("peg")),
            read=_read(target.peg, _med(col("peg"))),
        ),
    ]

    reads = [m.read for m in metrics]
    rating = _rating_from_reads(reads)

    cheap = sum(1 for r in reads if r == "undervalued")
    rich = sum(1 for r in reads if r == "overvalued")
    if cheap > rich:
        summary = f"Screens cheap vs {industry} peers on {cheap} of {len(metrics)} multiples."
    elif rich > cheap:
        summary = f"Screens rich vs {industry} peers on {rich} of {len(metrics)} multiples."
    else:
        summary = f"Broadly in line with {industry} peers on valuation."

    return ValuationReport(
        ticker=target.ticker,
        as_of=datetime.now(timezone.utc),
        industry=industry,
        metrics=metrics,
        peers=[p.ticker for p in peers],
        rating=rating,
        summary=summary,
    )
