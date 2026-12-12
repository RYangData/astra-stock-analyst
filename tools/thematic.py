"""Thematic Trades Scan — surface current plays in a sector/theme.

Two depths (per plan):
  - scan_theme(): quick Claude + web-search pass -> a ScanResult of candidates.
  - deep_dive(): a fuller, cited research brief on one candidate ticker.

Both go through tools.llm (web-search-enabled). Results are pydantic models so
the dashboard, MCP server, and store all share one shape. Candidates are meant
to be fed into score_stock() for full fundamental analysis.
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import ScanResult, ThematicCandidate
from tools import llm

DEFAULT_THEMES = ["AI", "tech", "space"]

_SCAN_SYSTEM = (
    "You are a sell-side thematic analyst. You surface timely, liquid, "
    "publicly-traded equities tied to a theme, grounded in this week's real news. "
    "You never invent tickers or figures; every candidate ties to a real catalyst "
    "you can cite. Prefer quality over quantity."
)


def scan_theme(theme: str, *, window: str = "this week", max_candidates: int = 6) -> ScanResult:
    """Quick scan: return candidate tickers for a theme with thesis + catalyst.

    Args:
        theme: e.g. "AI infrastructure", "space", "semiconductors".
        window: time horizon for "current" plays (e.g. "this week", "this month").
        max_candidates: cap on returned tickers.
    """
    has_search = llm.supports_web_search()
    if has_search:
        source_line = (
            f"Use web search for current catalysts topical {window}. Sources must be real URLs."
        )
        caveat = ""
    else:
        # No server-side web search on this provider — lean on the model's knowledge and
        # be explicit that catalysts are from training, not a live feed.
        source_line = (
            "No live web access is available; draw on your knowledge of these companies. "
            "Leave sources as an empty list."
        )
        caveat = "Note: generated from model knowledge (no live web search on this backend). "

    prompt = (
        f"Identify the most compelling publicly-traded stock plays on the theme "
        f"'{theme}'. {source_line}\n"
        f"Return up to {max_candidates} candidates as ONLY this JSON:\n"
        f'{{"summary": string, "candidates": [{{"ticker": string, "sector": string, '
        f'"thesis": string, "catalyst": string, "confidence": "high"|"medium"|"low", '
        f'"sources": [string]}}]}}\n'
        f"Tickers must be real and currently listed."
    )
    try:
        data = llm.complete_json(
            prompt,
            system=_SCAN_SYSTEM,
            tools=[llm.web_search_tool(max_uses=6)] if has_search else None,
            max_tokens=2048,
        )
    except llm.LLMError as e:
        return ScanResult(
            theme=theme,
            ran_at=datetime.now(timezone.utc),
            summary=f"Scan unavailable: {e}",
            candidates=[],
        )

    candidates = []
    for c in data.get("candidates", []):
        try:
            candidates.append(
                ThematicCandidate(
                    ticker=str(c["ticker"]).upper(),
                    theme=theme,
                    sector=c.get("sector", ""),
                    thesis=c.get("thesis", ""),
                    catalyst=c.get("catalyst", ""),
                    confidence=c.get("confidence", "medium"),
                    sources=c.get("sources", []),
                )
            )
        except (KeyError, TypeError):
            continue

    return ScanResult(
        theme=theme,
        ran_at=datetime.now(timezone.utc),
        summary=caveat + data.get("summary", ""),
        candidates=candidates[:max_candidates],
    )


def scan_default_themes(max_per_theme: int = 4) -> list[ScanResult]:
    """Run the user's default themes (AI, tech, space)."""
    return [scan_theme(t, max_candidates=max_per_theme) for t in DEFAULT_THEMES]


def deep_dive(ticker: str) -> str:
    """A fuller, cited research brief on one ticker (markdown).

    For the heavyweight 'deep research' path. Returns a narrative the dashboard
    or a CLI agent can render directly.
    """
    prompt = (
        f"Write a concise but thorough fundamental research brief on {ticker}. Use web "
        f"search for the latest data. Cover: (1) business + moat, (2) revenue growth and "
        f"guidance, (3) margins / operating profit, (4) backlog or demand signals, "
        f"(5) valuation (P/E, forward P/E, PEG vs peers), (6) key risks, (7) the bull and "
        f"bear case in one line each. Cite sources inline as [domain]. Be specific with "
        f"numbers; never fabricate."
    )
    try:
        return llm.complete(
            prompt,
            system=_SCAN_SYSTEM,
            tools=[llm.web_search_tool(max_uses=8)],
            max_tokens=3000,
        )
    except llm.LLMError as e:
        return f"Deep-dive unavailable: {e}"
