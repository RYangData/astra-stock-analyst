"""The analyst's callable capabilities, defined once.

Each function is a thin JSON-returning wrapper over a pure function in
``tools/``. The same list is published two ways:

- ``agents.toolbox.default_toolbox()`` turns it into Claude tool definitions for
  the in-app orchestrator and the financial-services agent chats;
- ``mcp_server/fundamentals_server.py`` registers it with FastMCP for Claude
  Code and other MCP clients.

The docstring summary becomes the tool description and the ``Args:`` section
the per-parameter descriptions, so a capability is documented in one place.
"""

from __future__ import annotations

from collections.abc import Callable

from tools import analyst as _analyst
from tools import coverage as _coverage
from tools import news as _news
from tools import sector as _sector
from tools import technicals as _technicals
from tools import thematic as _thematic
from tools import tracking as _tracking
from tools import valuation as _valuation
from tools.fundamentals import get_fundamentals as _get_fundamentals
from tools.scoring import score_stock as _score_stock


def get_fundamentals(ticker: str) -> dict:
    """Fetch current fundamentals and momentum for a stock ticker.

    Returns price, P/E, forward P/E, PEG, EPS, revenue growth YoY (%), operating
    margin (%), 50/200-day moving averages, 14-day RSI and the next earnings
    date. Backlog and guidance are left null.

    Args:
        ticker: Stock symbol, e.g. "NVDA", "ASML", "RKLB".
    """
    return _get_fundamentals(ticker).model_dump(mode="json")


def score_stock(ticker: str) -> dict:
    """Score a stock: deterministic 0-100 composite plus a bullish/neutral/bearish verdict.

    Rates valuation, growth, profitability and momentum as strong/ok/weak/na with
    a note each. Use this for a one-shot read on any stock.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _score_stock(_get_fundamentals(ticker)).model_dump(mode="json")


def quick_take(ticker: str) -> dict:
    """Valuation against real listed peers, with a verdict and a short narrative.

    Use for "is X undervalued versus its peers or industry" questions.

    Args:
        ticker: Stock symbol, e.g. "CSIQ".
    """
    return _analyst.quick_take(ticker)


def valuation(ticker: str) -> dict:
    """Relative-valuation comp sheet: target vs peer median on P/E, forward P/E, EV/EBITDA, EV/Sales and PEG.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _valuation.valuation_report(ticker).model_dump(mode="json")


def technicals(ticker: str) -> dict:
    """Technical picture: trend, 50/200-day averages and crosses, RSI(14), MACD, support/resistance, relative strength.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _technicals.get_technicals(ticker).model_dump(mode="json")


def news_analysis(ticker: str) -> dict:
    """Recent headlines and 1D/1W/1M price-move attribution for a ticker.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _news.news_analysis(ticker).model_dump(mode="json")


def sector_analysis(ticker: str) -> dict:
    """The ticker's peer group scored and ranked, the sector ETF's move, and cheapest/dearest screens.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _sector.sector_report(ticker).model_dump(mode="json")


def coverage_report(ticker: str) -> dict:
    """Full coverage report: BUY/HOLD/SELL, composite, returns, fundamentals, valuation, technicals, news, sector, thesis.

    Heavier than score_stock; use it when asked to cover a stock comprehensively.

    Args:
        ticker: Stock symbol, e.g. "NVDA".
    """
    return _coverage.coverage_report(ticker).model_dump(mode="json")


def scan_theme(theme: str, max_candidates: int = 6) -> dict:
    """Find listed stocks tied to a theme, each with a thesis, catalyst, confidence and sources.

    Args:
        theme: e.g. "AI infrastructure", "space", "semiconductors".
        max_candidates: Cap on returned candidates.
    """
    return _thematic.scan_theme(theme, max_candidates=max_candidates).model_dump(mode="json")


def deep_dive(ticker: str) -> dict:
    """A longer research brief on one ticker (markdown): business, growth, margins, valuation, risks, bull/bear case.

    Args:
        ticker: Stock symbol, e.g. "RKLB".
    """
    return {"ticker": ticker.upper(), "brief": _thematic.deep_dive(ticker)}


def list_tracked() -> list[dict]:
    """List the tracked watchlist with alert rules and last-update times."""
    return [s.model_dump(mode="json") for s in _tracking.list_tracked()]


def track_stock(ticker: str) -> dict:
    """Add a ticker to the daily-tracked watchlist (idempotent).

    Args:
        ticker: Stock symbol, e.g. "PLTR".
    """
    return _tracking.track(ticker).model_dump(mode="json")


def untrack_stock(ticker: str) -> dict:
    """Remove a ticker from the watchlist.

    Args:
        ticker: Stock symbol to stop tracking.
    """
    return {"removed": _tracking.untrack(ticker)}


CAPABILITIES: list[Callable[..., object]] = [
    get_fundamentals,
    score_stock,
    quick_take,
    valuation,
    technicals,
    news_analysis,
    sector_analysis,
    coverage_report,
    scan_theme,
    deep_dive,
    list_tracked,
    track_stock,
    untrack_stock,
]
