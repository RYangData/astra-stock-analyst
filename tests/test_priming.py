"""Session snapshot that opens every orchestrator conversation (no network)."""

from __future__ import annotations

import json
from datetime import date

from agents.priming import opening_turn, session_snapshot


def test_snapshot_without_watchlist(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_DB", str(tmp_path / "a.db"))
    snap = session_snapshot(today=date(2026, 1, 5))
    assert snap == {"today": "2026-01-05"}


def test_snapshot_lists_tracked_tickers(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_DB", str(tmp_path / "b.db"))
    from tools import tracking

    tracking.track("nvda")
    snap = session_snapshot(today=date(2026, 1, 5))
    assert snap["watchlist"] == [{"ticker": "NVDA", "score": None, "verdict": None, "scored_at": None}]


def test_opening_turn_puts_snapshot_before_question():
    msg = opening_turn("Is AMD cheap?", {"today": "2026-01-05"})
    assert msg["role"] == "user"
    first, second = msg["content"]
    assert first["text"].startswith("<session_snapshot>")
    assert json.loads(first["text"].split("\n", 1)[1].rsplit("\n", 1)[0]) == {"today": "2026-01-05"}
    assert second == {"type": "text", "text": "Is AMD cheap?"}
