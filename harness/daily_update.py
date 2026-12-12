"""Daily update harness — ralph-style headless loop for tracked stocks.

Mirrors the harness-engineering Ralph pattern: iterate the work-list, do one
refresh per ticker, append to history, write an append-only JSONL audit line,
and commit the data store so every day's change is reversible.

Run manually:   uv run python harness/daily_update.py
Run for one:    uv run python harness/daily_update.py NVDA
Scheduled:      see harness/launchd.example.plist (macOS) or use cron

On each tracked ticker:
  1. re-pull fundamentals (yfinance)
  2. detect earnings just-passed / imminent
  3. if earnings just passed OR material news -> research soft fields (LLM) + re-score
  4. append snapshot+score to metric_history (compute delta vs previous)
  5. log a JSONL audit entry (and optionally commit the data dir)
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import news, tracking  # noqa: E402
from tools.fundamentals import get_fundamentals  # noqa: E402
from tools.scoring import score_stock  # noqa: E402

LOG_DIR = ROOT / "data" / "logs"
DATA_DIR = ROOT / "data"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _log(event: dict) -> None:
    """Append one JSONL audit line (thread-safe enough for single-writer cron)."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    event = {"t": _now().isoformat(), **event}
    with (LOG_DIR / "daily_update.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def update_one(ticker: str) -> dict:
    """Refresh + score + record one ticker. Returns a delta summary."""
    snap = get_fundamentals(ticker)
    earn = news.detect_earnings(snap)

    # Enrich soft fields only when something likely changed (saves LLM spend).
    enriched = False
    if earn["just_reported"]:
        soft = news.research_soft_fields(ticker)
        snap.backlog = soft["backlog"]
        snap.revenue_guidance = soft["revenue_guidance"]
        snap.sources = soft["sources"]
        enriched = True

    card = score_stock(snap)
    prev = tracking.record(snap, card)
    delta = (card.overall - prev) if prev is not None else 0

    summary = {
        "ticker": ticker,
        "overall": card.overall,
        "delta": delta,
        "verdict": card.verdict,
        "earnings": earn,
        "enriched": enriched,
    }
    _log({"event": "update", **summary})
    return summary


def _commit_data() -> None:
    """Optionally commit the data dir so each day's change is reversible.

    Off by default (the public repo ignores data/). Set
    STOCK_ANALYST_COMMIT_DATA=1 to enable it in a private working copy.
    """
    import os

    if os.getenv("STOCK_ANALYST_COMMIT_DATA") != "1":
        return
    try:
        subprocess.run(["git", "-C", str(ROOT), "add", "data"], check=False, capture_output=True)
        subprocess.run(
            ["git", "-C", str(ROOT), "commit", "-m", f"daily update {_now().date()}"],
            check=False,
            capture_output=True,
        )
    except Exception:  # noqa: BLE001 - git is optional
        pass


def run(tickers: list[str] | None = None) -> list[dict]:
    """Update all tracked tickers (or a given subset)."""
    if tickers:
        work = [t.upper() for t in tickers]
    else:
        work = [s.ticker for s in tracking.list_tracked()]

    if not work:
        _log({"event": "noop", "reason": "no tracked stocks"})
        print("No tracked stocks. Add some with tools.tracking.track(<ticker>).")
        return []

    results = []
    for ticker in work:
        try:
            res = update_one(ticker)
            arrow = "▲" if res["delta"] > 0 else ("▼" if res["delta"] < 0 else "—")
            print(f"{ticker:6} {res['overall']:3} {arrow}{abs(res['delta'])}  {res['verdict']}")
            results.append(res)
        except Exception as e:  # noqa: BLE001 - one bad ticker shouldn't kill the run
            _log({"event": "error", "ticker": ticker, "error": str(e)})
            print(f"{ticker:6} ERROR: {e}")

    _commit_data()
    _log({"event": "done", "count": len(results)})
    return results


if __name__ == "__main__":
    run(sys.argv[1:] or None)
