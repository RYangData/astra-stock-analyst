"""Tracking tools — manage the watchlist and append metric history.

Thin functions over the store repos so the dashboard, MCP server, and daily
harness all share one implementation. Each opens its own connection (SQLite is
fine for this single-user local use).
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import FundamentalSnapshot, ScoreCard, TrackedStock
from store.db import NotFoundError, connect, init_db
from store.repositories import HistoryRepo, TrackedRepo


def _now() -> datetime:
    return datetime.now(timezone.utc)


def track(ticker: str, alert_on: list[str] | None = None) -> TrackedStock:
    """Add a ticker to the watchlist (idempotent)."""
    init_db()
    conn = connect()
    try:
        stock = TrackedStock(
            ticker=ticker.strip().upper(),
            added_at=_now(),
            alert_on=alert_on or ["earnings", "guidance_change"],
        )
        return TrackedRepo(conn).add(stock)
    finally:
        conn.close()


def untrack(ticker: str) -> bool:
    """Remove a ticker. Returns True if it was tracked."""
    conn = connect()
    try:
        TrackedRepo(conn).remove(ticker)
        return True
    except NotFoundError:
        return False
    finally:
        conn.close()


def list_tracked() -> list[TrackedStock]:
    """All tracked tickers."""
    init_db()
    conn = connect()
    try:
        return TrackedRepo(conn).list()
    finally:
        conn.close()


def record(snapshot: FundamentalSnapshot, card: ScoreCard) -> int | None:
    """Append a snapshot+score to history; return the prior overall (for delta)."""
    init_db()
    conn = connect()
    try:
        hist = HistoryRepo(conn)
        prev = hist.previous_overall(snapshot.ticker)
        hist.append(snapshot, card)
        TrackedRepo(conn).touch(snapshot.ticker, snapshot.as_of)
        return prev
    finally:
        conn.close()


def latest_card(ticker: str) -> ScoreCard | None:
    """Most recent stored ScoreCard, or None if no history."""
    conn = connect()
    try:
        _, card = HistoryRepo(conn).latest(ticker)
        return card
    except NotFoundError:
        return None
    finally:
        conn.close()


def watchlist_overview() -> list[dict]:
    """Assemble a row per tracked name for the Watchlist page (no live fetch).

    Reads from the persisted store + score cache only, so the page renders
    instantly. Each row carries the canonical rating, score + delta-since-prior,
    valuation/growth metrics, returns (from the stored snapshot), and an
    earnings-soon flag. Names with no data yet still appear (status 'no data').
    """
    from tools import news
    from tools.coverage import verdict_from_card

    init_db()
    conn = connect()
    try:
        tracked = TrackedRepo(conn).list()
        hist = HistoryRepo(conn)
        from store.repositories import ScoreCacheRepo

        cache = ScoreCacheRepo(conn).all_scores()

        rows: list[dict] = []
        for stock in tracked:
            t = stock.ticker.upper()
            row: dict = {
                "ticker": t,
                "added_at": stock.added_at,
                "last_update": stock.last_update,
                "rating": None,
                "score": None,
                "delta": None,
                "pe": None,
                "forward_pe": None,
                "peg": None,
                "rev_growth": None,
                "op_margin": None,
                "earnings_flag": "",
                "status": "no data",
            }

            # Canonical rating + score from the freshest source available.
            try:
                snap, card = hist.latest(t)
                rec, comp = verdict_from_card(card)
                row.update(rating=rec, score=comp, status="ok")
                prev = hist.previous_overall(t)
                if prev is not None:
                    row["delta"] = comp - prev
                # Earnings-soon flag from the stored snapshot.
                e = news.detect_earnings(snap, window_days=7)
                if e["just_reported"]:
                    row["earnings_flag"] = "📊 just reported"
                elif e["upcoming"] or (e["days_until"] is not None and 0 <= e["days_until"] <= 7):
                    row["earnings_flag"] = f"🔔 earnings {e['days_until']}d"
            except NotFoundError:
                pass

            # Valuation/growth metrics — prefer the hourly score cache (fresher).
            cs = cache.get(t)
            if cs:
                row.update(
                    rating=row["rating"] or cs.recommendation,
                    score=row["score"] if row["score"] is not None else cs.composite,
                    pe=cs.pe, forward_pe=cs.forward_pe, peg=cs.peg,
                    rev_growth=cs.rev_growth, op_margin=cs.op_margin,
                    status="ok",
                )
            rows.append(row)
        return rows
    finally:
        conn.close()
