"""News + earnings detection + move attribution.

`detect_earnings` and `compute_moves` are pure (date/price math). `fetch_news`
and `research_soft_fields` use the LLM (with web search when the backend
supports it). `news_analysis` is the unified tool the agent/coverage page calls:
deterministic 1D/1W/1M move stats + yfinance headlines + an LLM narrative tying
moves to news. All LLM calls degrade gracefully so nothing crashes on an API
hiccup or a provider without web search.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd

from models.schemas import FundamentalSnapshot, NewsDigest, NewsItem, PriceMove
from tools import llm


def detect_earnings(snapshot: FundamentalSnapshot, *, window_days: int = 2) -> dict:
    """Flag earnings that just passed or are imminent (pure date math)."""
    today = datetime.now(timezone.utc).date()
    ned = snapshot.next_earnings_date
    if isinstance(ned, datetime):
        ned = ned.date()
    if not isinstance(ned, date):
        return {"upcoming": False, "just_reported": False, "days_until": None}
    days = (ned - today).days
    return {
        "upcoming": 0 <= days <= window_days,
        "just_reported": -window_days <= days < 0,
        "days_until": days,
    }


def fetch_news(ticker: str, *, max_items: int = 5) -> list[str]:
    """Recent material headlines for a ticker via web search. Best-effort."""
    try:
        text = llm.complete(
            f"List up to {max_items} of the most material, recent news headlines for the "
            f"stock {ticker} that could move fundamentals (earnings, guidance, contracts, "
            f"backlog, downgrades). One per line, newest first, with the source domain in "
            f"parentheses. If nothing material, reply 'NONE'.",
            tools=[llm.web_search_tool(max_uses=3)],
            max_tokens=512,
        )
    except llm.LLMError:
        return []
    if not text or text.strip().upper().startswith("NONE"):
        return []
    return [line.strip("-• ").strip() for line in text.splitlines() if line.strip()][:max_items]


def research_soft_fields(ticker: str) -> dict:
    """Research backlog + forward revenue guidance via web search.

    Returns {"backlog": str|None, "revenue_guidance": str|None, "sources": [...]}.
    Always include source URLs; never fabricate figures.
    """
    prompt = (
        f"Research two things for {ticker} from recent filings, earnings calls, or reputable "
        f"financial news:\n"
        f"1. backlog — any disclosed order backlog / remaining performance obligations (value + "
        f"context), or null if not disclosed.\n"
        f"2. revenue_guidance — management's forward revenue growth guidance (a range/number), or "
        f"null.\n"
        f"Return ONLY JSON: {{\"backlog\": string|null, \"revenue_guidance\": string|null, "
        f"\"sources\": [string]}}. Sources must be real URLs you used. Do not invent figures."
    )
    try:
        data = llm.complete_json(prompt, tools=[llm.web_search_tool(max_uses=4)], max_tokens=1024)
    except llm.LLMError:
        return {"backlog": None, "revenue_guidance": None, "sources": []}
    return {
        "backlog": data.get("backlog"),
        "revenue_guidance": data.get("revenue_guidance"),
        "sources": data.get("sources", []),
    }


# ── Move attribution + news digest ──────────────────────────────────────────
_WINDOWS = {"1D": 1, "1W": 5, "1M": 21}  # trading sessions


def compute_moves(closes: pd.Series, volumes: pd.Series | None = None) -> list[PriceMove]:
    """Pure: 1D/1W/1M returns + volume-vs-average ratio from a close series."""
    moves: list[PriceMove] = []
    if closes is None or len(closes) < 2:
        return moves
    last = float(closes.iloc[-1])
    avg_vol = float(volumes.tail(63).mean()) if volumes is not None and len(volumes) else None

    for label, sessions in _WINDOWS.items():
        if len(closes) <= sessions:
            continue
        prior = float(closes.iloc[-1 - sessions])
        pct = round((last / prior - 1) * 100, 2) if prior else None
        vol_ratio = None
        if avg_vol and volumes is not None and len(volumes) > sessions:
            recent_vol = float(volumes.tail(sessions).mean())
            if avg_vol:
                vol_ratio = round(recent_vol / avg_vol, 2)
        moves.append(PriceMove(window=label, pct_change=pct, volume_vs_avg=vol_ratio))
    return moves


def fetch_yf_news(ticker: str, *, max_items: int = 8) -> list[NewsItem]:
    """Real recent headlines from the yfinance per-ticker news feed. Best-effort."""
    import yfinance as yf

    items: list[NewsItem] = []
    try:
        raw = yf.Ticker(ticker.upper()).news or []
    except Exception:  # noqa: BLE001
        return items

    for n in raw[:max_items]:
        # yfinance returns either flat dicts (legacy) or {"content": {...}} (new).
        content = n.get("content", n) if isinstance(n, dict) else {}
        title = content.get("title") or n.get("title", "")
        if not title:
            continue
        pub = (
            content.get("provider", {}).get("displayName")
            if isinstance(content.get("provider"), dict)
            else n.get("publisher", "")
        )
        link = ""
        if isinstance(content.get("canonicalUrl"), dict):
            link = content["canonicalUrl"].get("url", "")
        link = link or n.get("link", "")
        ts = n.get("providerPublishTime")
        published = None
        if ts:
            try:
                published = datetime.fromtimestamp(ts, tz=timezone.utc)
            except (TypeError, ValueError, OSError):
                published = None
        items.append(
            NewsItem(ticker=ticker.upper(), title=title, publisher=pub or "", link=link,
                     published=published)
        )
    return items


def news_analysis(ticker: str, *, max_items: int = 6) -> NewsDigest:
    """Unified move analysis: 1D/1W/1M returns + headlines + LLM attribution.

    Deterministic move stats from price history; real headlines from yfinance;
    an LLM narrative ties the two together (works on any backend — no web search
    needed). The agent and the coverage page both call this.
    """
    import yfinance as yf

    ticker = ticker.strip().upper()
    digest = NewsDigest(ticker=ticker, as_of=datetime.now(timezone.utc))

    try:
        hist = yf.Ticker(ticker).history(period="3mo", interval="1d")
    except Exception:  # noqa: BLE001
        hist = pd.DataFrame()
    if not hist.empty:
        digest.moves = compute_moves(hist["Close"], hist.get("Volume"))

    digest.headlines = fetch_yf_news(ticker, max_items=max_items)

    # LLM narrative: attribute the moves using the real headlines (no fabrication).
    move_str = "; ".join(
        f"{m.window} {m.pct_change:+.1f}%" for m in digest.moves if m.pct_change is not None
    )
    head_str = "\n".join(f"- {h.title} ({h.publisher})" for h in digest.headlines) or "none"
    if move_str:
        prompt = (
            f"{ticker} recent price moves: {move_str}.\n"
            f"Recent headlines:\n{head_str}\n\n"
            "In 2-4 sentences, explain what most plausibly drove these moves, linking to the "
            "headlines where they fit. If the headlines don't explain a move, say it looks like "
            "sector/market drift rather than guessing. Do not invent news or figures."
        )
        try:
            digest.summary = llm.complete(prompt, max_tokens=400)
        except llm.LLMError as e:
            digest.summary = f"(Move attribution unavailable: {e})"

    # Per-window attribution: attach the summary's framing to 1D for the header.
    return digest
