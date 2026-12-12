"""Coverage unifier — everything for one name in a single CoverageReport.

This is the engine behind the unified Coverage Page and the structured object an
agent gets for full bespoke analysis. It assembles the sub-views (fundamentals,
scorecard, relative valuation, technicals, news/moves, sector context), then
lands a discrete sell-side recommendation (BUY / HOLD / SELL) with a reason —
replacing the bare 0-100 score as the headline call.

Rating logic (transparent, deterministic): blend four pillars —
  Quality+Growth (from the fundamental scorecard), Valuation (relative comp),
  and Technicals — into a composite, then map to BUY/HOLD/SELL with a one-line
  reason naming the dominant driver. The LLM only writes the prose thesis; the
  call itself is rules-based so it's reproducible.

Each section is optional/independent: `coverage_report(..., light=True)` skips
the slow LLM/peer steps for fast list rendering.
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import (
    CoverageReport,
    Recommendation,
    ReturnsBlock,
    ScoreCard,
    TechnicalSnapshot,
    ValuationReport,
)
from tools import llm, news, sector, technicals, valuation
from tools.fundamentals import get_fundamentals
from tools.scoring import score_stock

_RATING_POINTS = {"strong": 100.0, "ok": 60.0, "weak": 20.0, "na": 50.0}


def _returns(ticker: str) -> ReturnsBlock:
    """1D/1W/1M/YTD/1Y price returns (pure-ish: one history pull)."""
    import yfinance as yf

    rb = ReturnsBlock()
    try:
        h = yf.Ticker(ticker.upper()).history(period="1y")["Close"]
    except Exception:  # noqa: BLE001
        return rb
    if h.empty:
        return rb
    last = float(h.iloc[-1])

    def ret(sessions: int) -> float | None:
        if len(h) <= sessions:
            return None
        prior = float(h.iloc[-1 - sessions])
        return round((last / prior - 1) * 100, 2) if prior else None

    rb.d1, rb.w1, rb.m1 = ret(1), ret(5), ret(21)
    rb.y1 = round((last / float(h.iloc[0]) - 1) * 100, 2) if float(h.iloc[0]) else None
    # YTD: first close on/after Jan 1 of the current year.
    ytd_slice = h[h.index >= f"{h.index[-1].year}-01-01"]
    if len(ytd_slice) > 1 and float(ytd_slice.iloc[0]):
        rb.ytd = round((last / float(ytd_slice.iloc[0]) - 1) * 100, 2)
    return rb


def _recommend(
    scorecard: ScoreCard,
    val: ValuationReport | None,
    tech: TechnicalSnapshot | None,
) -> tuple[Recommendation, int, str]:
    """Blend pillars into a composite + BUY/HOLD/SELL + reason. Deterministic."""
    # Pillars on a 0-100 scale.
    quality = _RATING_POINTS[scorecard.profitability.rating]
    growth = _RATING_POINTS[scorecard.growth.rating]
    val_pts = _RATING_POINTS[val.rating] if val else _RATING_POINTS[scorecard.valuation.rating]
    tech_pts = _RATING_POINTS[tech.rating] if tech else 50.0

    # Weights: valuation 30, growth 25, quality 25, technicals 20.
    composite = round(val_pts * 0.30 + growth * 0.25 + quality * 0.25 + tech_pts * 0.20)

    if composite >= 70:
        rec: Recommendation = "BUY"
    elif composite >= 45:
        rec = "HOLD"
    else:
        rec = "SELL"

    # Reason: name the dominant supporting/detracting pillar.
    pillars = {
        "valuation": val_pts,
        "growth": growth,
        "quality": quality,
        "technicals": tech_pts,
    }
    top = max(pillars, key=pillars.get)
    bottom = min(pillars, key=pillars.get)
    if rec == "BUY":
        reason = f"{top} is the standout; composite {composite}/100."
    elif rec == "SELL":
        reason = f"{bottom} drags the call; composite {composite}/100."
    else:
        reason = f"mixed — {top} supports, {bottom} weighs; composite {composite}/100."
    return rec, composite, reason


def verdict_from_card(scorecard: ScoreCard) -> tuple[Recommendation, int]:
    """Canonical BUY/HOLD/SELL + composite from a stored ScoreCard.

    Single source of truth for the headline call wherever a full CoverageReport
    isn't built (sidebar rail, sector tables). Uses the SAME _recommend logic the
    coverage header uses in light mode (val/tech omitted), so a name never shows
    one number in the rail and a different one on its coverage page.
    """
    rec, comp, _ = _recommend(scorecard, None, None)
    return rec, comp


def _thesis(report_bits: dict) -> str:
    """One-paragraph LLM thesis grounded in the assembled numbers. Best-effort."""
    prompt = (
        "Write a 2-3 sentence equity-research thesis using ONLY these facts. Cover the call, "
        "the main support, and the key risk. Do not invent figures.\n\n"
        + "\n".join(f"{k}: {v}" for k, v in report_bits.items() if v)
    )
    try:
        return llm.complete(prompt, max_tokens=300)
    except llm.LLMError as e:
        return f"(Thesis unavailable: {e})"


def coverage_report(ticker: str, *, light: bool = False) -> CoverageReport:
    """Assemble the full coverage view for one name.

    light=True: fundamentals + scorecard + returns only (fast, for list rows).
    Full: adds relative valuation, technicals, news/moves, sector, and thesis.
    """
    ticker = ticker.strip().upper()
    fundamentals = get_fundamentals(ticker)
    scorecard = score_stock(fundamentals)
    returns = _returns(ticker)

    report = CoverageReport(
        ticker=ticker,
        as_of=datetime.now(timezone.utc),
        name=fundamentals.name,
        sector=fundamentals.sector,
        price=fundamentals.price,
        fundamentals=fundamentals,
        scorecard=scorecard,
        returns=returns,
    )

    if light:
        rec, comp, reason = _recommend(scorecard, None, None)
        report.recommendation, report.composite, report.rating_reason = rec, comp, reason
        return report

    # Full assembly — each section degrades independently on error.
    try:
        report.technicals = technicals.get_technicals(ticker, fundamentals.sector)
    except Exception:  # noqa: BLE001
        report.technicals = None
    try:
        report.valuation = valuation.valuation_report(ticker)
    except Exception:  # noqa: BLE001
        report.valuation = None
    try:
        report.news = news.news_analysis(ticker)
    except Exception:  # noqa: BLE001
        report.news = None
    try:
        report.sector_view = sector.sector_report(ticker)
    except Exception:  # noqa: BLE001
        report.sector_view = None

    rec, comp, reason = _recommend(scorecard, report.valuation, report.technicals)
    report.recommendation, report.composite, report.rating_reason = rec, comp, reason

    report.thesis = _thesis(
        {
            "ticker": ticker,
            "recommendation": rec,
            "composite": comp,
            "P/E": fundamentals.pe,
            "forward P/E": fundamentals.forward_pe,
            "PEG": fundamentals.peg,
            "revenue growth %": fundamentals.revenue_growth_yoy,
            "operating margin %": fundamentals.operating_margin,
            "valuation read": report.valuation.summary if report.valuation else None,
            "technical posture": report.technicals.summary if report.technicals else None,
            "1M return %": returns.m1,
        }
    )
    _save_coverage(report)  # persist so the page can show it instantly next time
    return report


def _save_coverage(report: CoverageReport) -> None:
    """Persist a full coverage report (best-effort — never block on a store error)."""
    try:
        from store.db import connect, init_db
        from store.repositories import CoverageCacheRepo

        init_db()
        conn = connect()
        try:
            CoverageCacheRepo(conn).upsert(report)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def cached_coverage(ticker: str) -> CoverageReport | None:
    """The last persisted coverage report for `ticker`, or None if never built."""
    try:
        from store.db import NotFoundError, connect
        from store.repositories import CoverageCacheRepo

        conn = connect()
        try:
            return CoverageCacheRepo(conn).get(ticker)
        except NotFoundError:
            return None
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return None


if __name__ == "__main__":  # CLI: python -m tools.coverage NVDA
    import sys

    sym = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    r = coverage_report(sym)
    print(f"{r.ticker} {r.recommendation} {r.composite}/100 — {r.rating_reason}")
    print("thesis:", r.thesis)
