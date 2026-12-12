"""Financial Modeling Prep (FMP) provider — reliable, fast market data.

Used when FMP_API_KEY is set (loaded from .env). FMP's /stable/ endpoints are
authoritative and rate-limit-friendly (300 req/min on Starter), unlike the
free yfinance feed. This module fetches a FundamentalSnapshot for a ticker and
also exposes the extra multiples (EV/EBITDA, EV/Sales) the valuation comp uses.

Pure HTTP via stdlib urllib; no heavy deps. Network only — no scoring/LLM.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from models.schemas import FundamentalSnapshot

_BASE = "https://financialmodelingprep.com/stable"
_ROOT = Path(__file__).resolve().parent.parent


class FMPLimitError(RuntimeError):
    """Raised when FMP returns a rate/daily-limit error (429 / 'Limit Reach')."""


def _load_env_key() -> str | None:
    """FMP_API_KEY from environment, falling back to the project .env file."""
    key = os.getenv("FMP_API_KEY")
    if key:
        return key.strip()
    env = _ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("FMP_API_KEY="):
                return line.split("=", 1)[1].strip()
    return None


def available() -> bool:
    return bool(_load_env_key())


def _fetch(endpoint: str, symbol: str, params: str = ""):
    """Raw FMP fetch (header auth, 429 backoff). Returns parsed JSON or None."""
    key = _load_env_key()
    if not key:
        return None
    # Auth via the `apikey` HEADER (not query string) — the header path is the
    # supported one and is not throttled like the legacy ?apikey= query param.
    url = f"{_BASE}/{endpoint}?symbol={symbol}{params}"
    # Per-minute 429s are transient — back off and retry a few times. Only a
    # persistent limit (likely the daily cap) escalates to FMPLimitError.
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"apikey": key})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                if attempt < 3:
                    time.sleep(3 + attempt * 4)  # 3s, 7s, 11s
                    continue
                raise FMPLimitError("FMP limit persists after retries") from e
            return None
        except Exception:  # noqa: BLE001 - other network/parse errors -> None
            return None
        if isinstance(data, dict) and "Error Message" in data:
            if "Limit Reach" in data["Error Message"]:
                if attempt < 3:
                    time.sleep(3 + attempt * 4)
                    continue
                raise FMPLimitError(data["Error Message"])
            return None
        return data
    return None


def _get(endpoint: str, symbol: str) -> dict | None:
    """First record of an FMP response (the common single-object case)."""
    data = _fetch(endpoint, symbol)
    if isinstance(data, list):
        return data[0] if data else None
    return data if isinstance(data, dict) else None


def _get_list(endpoint: str, symbol: str, params: str = "") -> list:
    """Full list response (e.g. analyst-estimates over multiple years)."""
    data = _fetch(endpoint, symbol, params)
    return data if isinstance(data, list) else []


def _pct(v) -> float | None:
    """FMP reports margins/growth as fractions; render as percent."""
    if v is None:
        return None
    try:
        return round(float(v) * 100, 2)
    except (TypeError, ValueError):
        return None


def _num(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 4) if f not in (float("inf"), float("-inf")) else None


def _forward_pe(ticker: str, price: float | None) -> float | None:
    """Forward P/E = price ÷ nearest-future-FY consensus EPS (analyst-estimates)."""
    if not price or price <= 0:
        return None
    est = _get_list("analyst-estimates", ticker, params="&period=annual&limit=8")
    if not est:
        return None
    today = datetime.now(timezone.utc).date().isoformat()
    future = sorted(
        (e for e in est if str(e.get("date", ""))[:10] > today and _num(e.get("epsAvg"))),
        key=lambda e: e["date"],
    )
    if not future:
        return None
    eps = _num(future[0].get("epsAvg"))
    if not eps or eps <= 0:
        return None  # negative/zero forward EPS → forward P/E not meaningful
    return round(price / eps, 2)


def get_fundamentals_fmp(ticker: str) -> FundamentalSnapshot | None:
    """Build a FundamentalSnapshot from FMP. Returns None if unavailable."""
    ticker = ticker.strip().upper()
    quote = _get("quote", ticker)
    if not quote or quote.get("price") is None:
        return None  # no live quote -> treat as unavailable (let caller fall back)

    ratios = _get("ratios-ttm", ticker) or {}

    # Revenue growth: FMP financial-growth endpoint (annual). Best-effort.
    growth = _get("financial-growth", ticker) or {}

    # Forward P/E: FMP has no ready field — compute price ÷ next-FY analyst EPS.
    price = _num(quote.get("price"))
    fwd_pe = _forward_pe(ticker, price)

    next_earnings = None
    # quote sometimes carries earningsAnnouncement; otherwise leave None.
    ea = quote.get("earningsAnnouncement")
    if ea:
        try:
            next_earnings = datetime.fromisoformat(ea.replace("Z", "+00:00")).date()
        except (TypeError, ValueError):
            next_earnings = None

    return FundamentalSnapshot(
        ticker=ticker,
        as_of=datetime.now(timezone.utc),
        name=quote.get("name"),
        sector=None,  # quote has exchange, not GICS sector; profile endpoint has it
        price=price,
        pe=_num(quote.get("pe") or ratios.get("priceToEarningsRatioTTM")),
        forward_pe=fwd_pe,
        peg=_num(ratios.get("priceToEarningsGrowthRatioTTM")),
        eps=_num(quote.get("eps") or ratios.get("netIncomePerShareTTM")),
        revenue_growth_yoy=_pct(growth.get("revenueGrowth")),
        operating_margin=_pct(ratios.get("operatingProfitMarginTTM")),
        operating_income=None,
        ma_50=_num(quote.get("priceAvg50")),
        ma_200=_num(quote.get("priceAvg200")),
        rsi_14=None,  # computed in technicals from history instead
        next_earnings_date=next_earnings,
    )


def fmp_multiples(ticker: str) -> dict:
    """EV/EBITDA + EV/Sales from FMP key-metrics (for valuation comp)."""
    m = _get("key-metrics-ttm", ticker) or {}
    return {"ev_ebitda": _num(m.get("evToEBITDATTM")), "ev_sales": _num(m.get("evToSalesTTM"))}


def fmp_quality(ticker: str) -> dict:
    """Quality + analyst data for the long-term thesis (D/E, ROE, price target)."""
    ratios = _get("ratios-ttm", ticker) or {}
    metrics = _get("key-metrics-ttm", ticker) or {}
    target = _get("price-target-consensus", ticker) or {}
    return {
        "de_ratio": _num(ratios.get("debtToEquityRatioTTM")),
        "roe": _pct(metrics.get("returnOnEquityTTM")),
        "analyst_target": _num(target.get("targetMedian") or target.get("targetConsensus")),
    }


def fmp_profile_sector(ticker: str) -> str | None:
    """GICS sector from the profile endpoint."""
    p = _get("profile", ticker)
    return p.get("sector") if p else None
