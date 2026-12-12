"""Fetch hard fundamentals for a ticker via yfinance.

Pure data-fetch: no scoring, no LLM. Returns a `FundamentalSnapshot` with the
numeric fields populated. Soft fields (backlog/guidance) are left None here and
enriched separately by `tools.llm`.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

import pandas as pd

from models.schemas import FundamentalSnapshot


def _pct(value: float | None) -> float | None:
    """yfinance reports growth/margins as fractions (0.94); render as percent."""
    if value is None:
        return None
    try:
        return round(float(value) * 100, 2)
    except (TypeError, ValueError):
        return None


def _safe(value: object) -> float | None:
    """Coerce to float or None (yfinance returns NaN / None / 'Infinity')."""
    if value is None:
        return None
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if pd.isna(f) or f in (float("inf"), float("-inf")):
        return None
    return f


def _rsi_14(closes: "pd.Series") -> float | None:
    """Classic 14-period RSI from a close-price series."""
    if closes is None or len(closes) < 15:
        return None
    delta = closes.diff().dropna()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    if loss.empty or gain.empty:
        return None
    last_gain = gain.iloc[-1]
    last_loss = loss.iloc[-1]
    if pd.isna(last_gain) or pd.isna(last_loss) or last_loss == 0:
        return None
    rs = last_gain / last_loss
    return round(100 - (100 / (1 + rs)), 1)


def get_fundamentals(ticker: str) -> FundamentalSnapshot:
    """Pull fundamentals for `ticker`, preferring FMP when a key is configured.

    FMP (financialmodelingprep.com) is reliable + rate-limit-friendly; yfinance
    is the free fallback. The provider is transparent to every caller — the
    return type is identical.
    """
    from tools import fmp

    if fmp.available():
        snap = fmp.get_fundamentals_fmp(ticker)
        if snap is not None:
            # FMP quote lacks GICS sector; fill it (cheap, one call).
            if snap.sector is None:
                snap.sector = fmp.fmp_profile_sector(ticker)
            return snap
        # FMP missed. FMP Starter doesn't carry most non-US listings — those have
        # an exchange suffix (e.g. .SZ/.HK/.T/.KS/.SS/.DE/.L). For those, fall back
        # to the free yfinance feed. A bare US ticker that FMP lacks is treated as
        # dead (empty snapshot) — no fallback, to avoid yfinance rate-limit hangs.
        if "." in ticker:
            try:
                return _get_fundamentals_yf(ticker)
            except Exception:  # noqa: BLE001
                pass
        return FundamentalSnapshot(ticker=ticker.upper(), as_of=datetime.now(timezone.utc))
    return _get_fundamentals_yf(ticker)


def _get_fundamentals_yf(ticker: str) -> FundamentalSnapshot:
    """Pull fundamentals + momentum for `ticker` via yfinance (free fallback)."""
    import yfinance as yf

    ticker = ticker.strip().upper()
    tk = yf.Ticker(ticker)
    info = tk.info or {}

    # Momentum from ~1y of daily closes
    ma_50 = ma_200 = rsi = None
    try:
        hist = tk.history(period="1y", interval="1d")
        if not hist.empty:
            closes = hist["Close"]
            if len(closes) >= 50:
                ma_50 = round(float(closes.tail(50).mean()), 2)
            if len(closes) >= 200:
                ma_200 = round(float(closes.tail(200).mean()), 2)
            rsi = _rsi_14(closes)
    except Exception:  # noqa: BLE001 - history is best-effort
        pass

    next_earnings = None
    try:
        cal = tk.calendar
        if isinstance(cal, dict):
            dates = cal.get("Earnings Date")
            if dates:
                d = dates[0] if isinstance(dates, list) else dates
                next_earnings = d if hasattr(d, "year") else None
    except Exception:  # noqa: BLE001
        pass

    return FundamentalSnapshot(
        ticker=ticker,
        as_of=datetime.now(timezone.utc),
        name=info.get("shortName") or info.get("longName"),
        sector=info.get("sector"),
        price=_safe(info.get("currentPrice") or info.get("regularMarketPrice")),
        pe=_safe(info.get("trailingPE")),
        forward_pe=_safe(info.get("forwardPE")),
        peg=_safe(info.get("pegRatio") or info.get("trailingPegRatio")),
        eps=_safe(info.get("trailingEps")),
        revenue_growth_yoy=_pct(info.get("revenueGrowth")),
        operating_margin=_pct(info.get("operatingMargins")),
        operating_income=_safe(info.get("operatingCashflow") or info.get("ebitda")),
        ma_50=ma_50,
        ma_200=ma_200,
        rsi_14=rsi,
        next_earnings_date=next_earnings,
    )


if __name__ == "__main__":  # CLI: python -m tools.fundamentals NVDA
    sym = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    snap = get_fundamentals(sym)
    print(snap.model_dump_json(indent=2))
