"""Technical-analysis engine — trend, momentum, levels, relative strength.

The compute core (`compute_technicals`) is PURE: it takes price/volume frames in
and returns a TechnicalSnapshot, so it's fully testable with synthetic series.
`get_technicals(ticker)` is the thin yfinance-fetching wrapper.

Relative strength compares the stock's ~3-month return to its sector ETF and to
the S&P 500 (SPY) — the standard way to tell a stock's own move apart from the
sector/market move.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

import pandas as pd

from models.schemas import TechnicalSnapshot

# Map GICS-ish sector names (as yfinance reports them) to a liquid sector ETF.
SECTOR_ETF = {
    "Technology": "XLK",
    "Information Technology": "XLK",
    "Communication Services": "XLC",
    "Consumer Cyclical": "XLY",
    "Consumer Discretionary": "XLY",
    "Consumer Defensive": "XLP",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Financial Services": "XLF",
    "Financials": "XLF",
    "Healthcare": "XLV",
    "Industrials": "XLI",
    "Basic Materials": "XLB",
    "Materials": "XLB",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
}
MARKET_ETF = "SPY"


def _rsi(closes: pd.Series, period: int = 14) -> float | None:
    if closes is None or len(closes) < period + 1:
        return None
    delta = closes.diff().dropna()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    if gain.empty or loss.empty:
        return None
    g, ls = gain.iloc[-1], loss.iloc[-1]
    if pd.isna(g) or pd.isna(ls) or ls == 0:
        return None
    rs = g / ls
    return round(100 - (100 / (1 + rs)), 1)


def _macd(closes: pd.Series) -> tuple[float | None, float | None, float | None]:
    if closes is None or len(closes) < 35:
        return None, None, None
    ema12 = closes.ewm(span=12, adjust=False).mean()
    ema26 = closes.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    hist = macd - signal
    return (
        round(float(macd.iloc[-1]), 3),
        round(float(signal.iloc[-1]), 3),
        round(float(hist.iloc[-1]), 3),
    )


def _atr(closes: pd.Series, highs: pd.Series | None, lows: pd.Series | None,
         period: int = 14) -> float | None:
    """14-day Average True Range. Falls back to close-to-close range if no H/L."""
    if closes is None or len(closes) < period + 1:
        return None
    if highs is not None and lows is not None and len(highs) == len(closes):
        prev_close = closes.shift(1)
        tr = pd.concat(
            [(highs - lows).abs(), (highs - prev_close).abs(), (lows - prev_close).abs()],
            axis=1,
        ).max(axis=1)
    else:
        tr = closes.diff().abs()
    atr = tr.rolling(period).mean().iloc[-1]
    return round(float(atr), 2) if not pd.isna(atr) else None


def _cross(ma_fast: pd.Series, ma_slow: pd.Series, lookback: int = 10) -> tuple[bool, bool]:
    """Detect a golden/death cross of fast vs slow MA within `lookback` days."""
    pair = pd.concat([ma_fast, ma_slow], axis=1).dropna()
    if len(pair) < lookback + 1:
        return False, False
    fast, slow = pair.iloc[:, 0], pair.iloc[:, 1]
    diff = (fast - slow)
    recent = diff.tail(lookback + 1)
    signs = recent.apply(lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
    golden = death = False
    prev = signs.iloc[0]
    for s in signs.iloc[1:]:
        if prev <= 0 and s > 0:
            golden, death = True, False
        elif prev >= 0 and s < 0:
            death, golden = True, False
        if s != 0:
            prev = s
    return golden, death


def _rel_strength(stock: pd.Series, bench: pd.Series, days: int = 63) -> float | None:
    """Stock return minus benchmark return over ~`days` sessions (pct points)."""
    if stock is None or bench is None or len(stock) < days or len(bench) < days:
        return None
    s_ret = (stock.iloc[-1] / stock.iloc[-days] - 1) * 100
    b_ret = (bench.iloc[-1] / bench.iloc[-days] - 1) * 100
    if pd.isna(s_ret) or pd.isna(b_ret):
        return None
    return round(float(s_ret - b_ret), 1)


def compute_technicals(
    ticker: str,
    closes: pd.Series,
    *,
    highs: pd.Series | None = None,
    lows: pd.Series | None = None,
    sector_closes: pd.Series | None = None,
    market_closes: pd.Series | None = None,
    sector_etf: str | None = None,
) -> TechnicalSnapshot:
    """Pure TA computation from a close-price series (+ optional extras)."""
    snap = TechnicalSnapshot(ticker=ticker.upper(), as_of=datetime.now(timezone.utc))
    if closes is None or closes.empty:
        return snap

    price = float(closes.iloc[-1])
    snap.price = round(price, 2)
    snap.sector_etf = sector_etf

    ma50 = closes.rolling(50).mean()
    ma200 = closes.rolling(200).mean()
    snap.ma_50 = round(float(ma50.iloc[-1]), 2) if not pd.isna(ma50.iloc[-1]) else None
    snap.ma_200 = round(float(ma200.iloc[-1]), 2) if not pd.isna(ma200.iloc[-1]) else None

    if snap.ma_50 is not None:
        snap.above_50 = price > snap.ma_50
    if snap.ma_200 is not None:
        snap.above_200 = price > snap.ma_200
    snap.golden_cross, snap.death_cross = _cross(ma50, ma200)

    # Trend classification
    if snap.above_50 and snap.above_200:
        snap.trend = "up"
    elif snap.above_50 is False and snap.above_200 is False:
        snap.trend = "down"
    else:
        snap.trend = "sideways"

    snap.rsi_14 = _rsi(closes)
    snap.macd, snap.macd_signal, snap.macd_hist = _macd(closes)

    # 52-week range + support/resistance from recent swing
    window = closes.tail(252)
    if not window.empty:
        snap.high_52w = round(float(window.max()), 2)
        snap.low_52w = round(float(window.min()), 2)
    recent = closes.tail(63)
    lo_src = lows.tail(63) if lows is not None else recent
    hi_src = highs.tail(63) if highs is not None else recent
    if not recent.empty:
        snap.support = round(float(lo_src.min()), 2)
        snap.resistance = round(float(hi_src.max()), 2)

    snap.atr_14 = _atr(closes, highs, lows)

    snap.rs_vs_sector = _rel_strength(closes, sector_closes) if sector_closes is not None else None
    snap.rs_vs_market = _rel_strength(closes, market_closes) if market_closes is not None else None

    snap.rating = _technical_rating(snap)
    snap.summary = _technical_summary(snap)
    return snap


def _technical_rating(s: TechnicalSnapshot) -> str:
    """Bull/bear posture from trend + momentum. strong/ok/weak/na."""
    score = 0
    have = 0
    if s.above_50 is not None:
        have += 1
        score += 1 if s.above_50 else -1
    if s.above_200 is not None:
        have += 1
        score += 1 if s.above_200 else -1
    if s.macd_hist is not None:
        have += 1
        score += 1 if s.macd_hist > 0 else -1
    if s.golden_cross:
        score += 1
    if s.death_cross:
        score -= 1
    if s.rsi_14 is not None:
        have += 1
        if s.rsi_14 >= 70 or s.rsi_14 <= 30:
            score += 0  # extreme — neutral signal on its own
        elif s.rsi_14 > 50:
            score += 1
        else:
            score -= 1
    if have == 0:
        return "na"
    if score >= 2:
        return "strong"
    if score <= -2:
        return "weak"
    return "ok"


def _technical_summary(s: TechnicalSnapshot) -> str:
    bits: list[str] = []
    bits.append(f"Trend {s.trend}")
    if s.signals:
        bits.append(", ".join(s.signals))
    if s.rsi_14 is not None:
        bits.append(f"RSI {s.rsi_14:.0f}")
    if s.rs_vs_sector is not None:
        lead = "leading" if s.rs_vs_sector > 0 else "lagging"
        bits.append(f"{lead} sector ({s.rs_vs_sector:+.1f}pp)")
    return " · ".join(bits)


def get_technicals(ticker: str, sector: str | None = None) -> TechnicalSnapshot:
    """Fetch history + benchmarks and compute the technical snapshot."""
    import yfinance as yf

    ticker = ticker.strip().upper()
    tk = yf.Ticker(ticker)
    hist = tk.history(period="1y", interval="1d")
    if hist.empty:
        return TechnicalSnapshot(ticker=ticker, as_of=datetime.now(timezone.utc))

    if sector is None:
        sector = (tk.info or {}).get("sector")
    etf = SECTOR_ETF.get(sector or "", None)

    sector_closes = market_closes = None
    try:
        if etf:
            sector_closes = yf.Ticker(etf).history(period="1y")["Close"]
        market_closes = yf.Ticker(MARKET_ETF).history(period="1y")["Close"]
    except Exception:  # noqa: BLE001 - benchmarks are best-effort
        pass

    return compute_technicals(
        ticker,
        hist["Close"],
        highs=hist.get("High"),
        lows=hist.get("Low"),
        sector_closes=sector_closes,
        market_closes=market_closes,
        sector_etf=etf,
    )


if __name__ == "__main__":  # CLI: python -m tools.technicals NVDA
    sym = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    print(get_technicals(sym).model_dump_json(indent=2))
