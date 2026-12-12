"""What the orchestrator knows before the user's first question.

The opening user turn carries a small JSON snapshot ahead of the question:
today's date and, when the user tracks any tickers, each one's most recent
stored score. Watchlist questions can then be answered without a tool call,
while anything needing fresh numbers still goes through tools.

The snapshot sits in the user turn rather than the system prompt so the
system prompt and tool list stay byte-identical across requests (cacheable).
"""

from __future__ import annotations

import json
from datetime import date

from tools import tracking


def watchlist_snapshot() -> list[dict]:
    """One row per tracked ticker with its latest stored score, if any."""
    rows = []
    for stock in tracking.list_tracked():
        card = tracking.latest_card(stock.ticker)
        rows.append(
            {
                "ticker": stock.ticker,
                "score": card.overall if card else None,
                "verdict": card.verdict if card else None,
                "scored_at": card.as_of.date().isoformat() if card else None,
            }
        )
    return rows


def session_snapshot(today: date | None = None) -> dict:
    snap: dict = {"today": (today or date.today()).isoformat()}
    watchlist = watchlist_snapshot()
    if watchlist:
        snap["watchlist"] = watchlist
    return snap


def opening_turn(question: str, snapshot: dict | None = None) -> dict:
    """The first user message: the snapshot block, then the question."""
    snapshot = session_snapshot() if snapshot is None else snapshot
    return {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": "<session_snapshot>\n"
                + json.dumps(snapshot, indent=2)
                + "\n</session_snapshot>",
            },
            {"type": "text", "text": question},
        ],
    }
