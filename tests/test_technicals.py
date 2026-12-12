"""Pure TA computation tests — synthetic series, no network."""

from __future__ import annotations

import numpy as np
import pandas as pd

from tools import news
from tools.technicals import compute_technicals


def _series(values: list[float]) -> pd.Series:
    idx = pd.date_range("2025-01-01", periods=len(values), freq="D")
    return pd.Series(values, index=idx)


def test_uptrend_above_both_mas():
    # Steadily rising series -> price above 50 & 200 DMA -> trend up.
    closes = _series(list(np.linspace(50, 150, 260)))
    t = compute_technicals("TEST", closes)
    assert t.trend == "up"
    assert t.above_50 is True and t.above_200 is True
    assert t.rating in ("ok", "strong")


def test_downtrend_below_both_mas():
    closes = _series(list(np.linspace(150, 50, 260)))
    t = compute_technicals("TEST", closes)
    assert t.trend == "down"
    assert t.above_50 is False and t.above_200 is False
    assert t.rating in ("weak", "ok")


def test_rsi_computed_on_realistic_series():
    # Add noise so there are both up and down days (RSI needs a non-zero loss avg).
    rng = np.random.default_rng(42)
    vals = list(np.linspace(50, 150, 260) + rng.normal(0, 3, 260))
    t = compute_technicals("TEST", _series(vals))
    assert t.rsi_14 is not None
    assert 0 <= t.rsi_14 <= 100
    assert t.high_52w >= t.low_52w  # 52-week range sane


def test_relative_strength_sign():
    stock = _series(list(np.linspace(100, 130, 120)))  # +30%
    bench = _series(list(np.linspace(100, 110, 120)))  # +10%
    t = compute_technicals("TEST", stock, sector_closes=bench)
    assert t.rs_vs_sector is not None and t.rs_vs_sector > 0  # leading


def test_empty_series_safe():
    t = compute_technicals("TEST", pd.Series(dtype=float))
    assert t.rating == "na"
    assert t.price is None


def test_compute_moves():
    closes = _series([100, 101, 102, 103, 104, 110])  # last vs prior sessions
    vols = _series([1000, 1000, 1000, 1000, 1000, 2000])
    moves = news.compute_moves(closes, vols)
    by_window = {m.window: m for m in moves}
    assert "1D" in by_window
    assert by_window["1D"].pct_change is not None
