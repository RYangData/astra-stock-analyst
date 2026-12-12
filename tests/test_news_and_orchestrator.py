"""Pure-logic tests for earnings detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from models.schemas import FundamentalSnapshot
from tools import news


def _snap_with_earnings(days_from_now: int | None) -> FundamentalSnapshot:
    ned = None
    if days_from_now is not None:
        ned = (datetime.now(timezone.utc).date() + timedelta(days=days_from_now))
    return FundamentalSnapshot(
        ticker="T", as_of=datetime.now(timezone.utc), next_earnings_date=ned
    )


def test_detect_earnings_upcoming():
    d = news.detect_earnings(_snap_with_earnings(1))
    assert d["upcoming"] is True
    assert d["just_reported"] is False
    assert d["days_until"] == 1


def test_detect_earnings_just_reported():
    d = news.detect_earnings(_snap_with_earnings(-1))
    assert d["just_reported"] is True
    assert d["upcoming"] is False


def test_detect_earnings_none():
    d = news.detect_earnings(_snap_with_earnings(None))
    assert d["upcoming"] is False
    assert d["just_reported"] is False
    assert d["days_until"] is None


def test_detect_earnings_far_off():
    d = news.detect_earnings(_snap_with_earnings(30))
    assert d["upcoming"] is False
    assert d["days_until"] == 30
