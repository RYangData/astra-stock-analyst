"""Store + tracking tests — repos raise NotFoundError, history computes deltas."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from models.schemas import FundamentalSnapshot
from store.db import NotFoundError, connect, init_db
from store.repositories import HistoryRepo, TrackedRepo
from tools.scoring import score_stock


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Isolated SQLite DB per test."""
    monkeypatch.setenv("STOCK_ANALYST_DB", str(tmp_path / "test.db"))
    init_db()
    conn = connect()
    yield conn
    conn.close()


def _snap(ticker="TEST", **kw) -> FundamentalSnapshot:
    base = dict(ticker=ticker, as_of=datetime.now(timezone.utc))
    base.update(kw)
    return FundamentalSnapshot(**base)


def test_tracked_repo_add_get_remove(db):
    from models.schemas import TrackedStock

    repo = TrackedRepo(db)
    repo.add(TrackedStock(ticker="NVDA", added_at=datetime.now(timezone.utc)))
    assert repo.get("NVDA").ticker == "NVDA"
    assert [s.ticker for s in repo.list()] == ["NVDA"]
    repo.remove("NVDA")
    with pytest.raises(NotFoundError):
        repo.get("NVDA")


def test_remove_unknown_raises(db):
    with pytest.raises(NotFoundError):
        TrackedRepo(db).remove("ZZZZ")


def test_history_append_and_delta(db):
    repo = HistoryRepo(db)
    s1 = _snap(revenue_growth_yoy=5.0, operating_margin=5.0)  # weak -> low score
    s2 = _snap(revenue_growth_yoy=50.0, operating_margin=40.0, peg=0.8)  # strong -> high

    repo.append(s1, score_stock(s1))
    assert repo.previous_overall("TEST") is None  # only one row
    repo.append(s2, score_stock(s2))

    prev = repo.previous_overall("TEST")
    assert prev is not None
    latest_snap, latest_card = repo.latest("TEST")
    assert latest_card.overall > prev  # improvement recorded
    assert len(repo.history("TEST")) == 2


def test_latest_missing_raises(db):
    with pytest.raises(NotFoundError):
        HistoryRepo(db).latest("NOPE")


def test_tracking_tool_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCK_ANALYST_DB", str(tmp_path / "t.db"))
    from tools import tracking

    tracking.track("pltr")
    assert [s.ticker for s in tracking.list_tracked()] == ["PLTR"]
    assert tracking.untrack("PLTR") is True
    assert tracking.untrack("PLTR") is False  # already gone
    assert tracking.list_tracked() == []
