"""Tactical coverage report — the TickZen-style screen for one ticker.

Assembles the composite score + technical checklist, short-term tactical
guidance (signal, tail-risk shock simulation, regime, options-flow proxy,
ATR-based entry/target/stop), and a long-term thesis (fair value vs peers,
D/E, ROE, analyst target).

Honesty about sources:
  - Trend/RSI/MACD/ATR/levels        → computed from real price history
  - D/E, ROE, analyst target          → FMP (or yfinance fallback)
  - Fair value                        → peer-blended (valuation comp)
  - Market regime                     → real SPY vs its 200d SMA
  - Options-flow bias / "IV Rank"     → PROXY from realized-volatility percentile
    + trend (FMP Starter has no live options chain) — labelled as a proxy.
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import (
    ChecklistItem,
    LongTermStrategy,
    ShockScenario,
    TacticalGuidance,
    TacticalReport,
    TechnicalSnapshot,
)
from tools import valuation
from tools.coverage import verdict_from_card
from tools.fundamentals import get_fundamentals
from tools.scoring import score_stock
from tools.technicals import get_technicals

# Assumed single-position portfolio weight for shock→portfolio-impact math.
_PORT_WEIGHT = 0.20
_TAIL_THRESHOLD = 10.0  # % safety threshold the gating checks against
_RSI_OVERSOLD = 30.0


def _market_regime() -> tuple[str, bool]:
    """Real regime read: SPY vs its 200-day SMA. Returns (label, is_bull)."""
    try:
        import yfinance as yf

        h = yf.Ticker("SPY").history(period="1y")["Close"]
        if len(h) >= 200:
            sma200 = float(h.tail(200).mean())
            if float(h.iloc[-1]) > sma200:
                return "🐂 Bull Market / Expansion (SPY trades above 200d SMA, favoring long setups)", True
            return "🐻 Risk-Off / Contraction (SPY below 200d SMA, favoring caution)", False
    except Exception:  # noqa: BLE001
        pass
    return "Neutral / Unclear regime", True


def _vol_rank(tech: TechnicalSnapshot, price: float | None) -> float | None:
    """Proxy 'IV Rank' from ATR-as-%-of-price mapped onto a 0-100 scale.

    Not a real implied-vol rank (no options feed on FMP Starter) — a realized-
    volatility proxy so the screen is populated and clearly labelled as such.
    """
    if not tech or not tech.atr_14 or not price:
        return None
    atr_pct = tech.atr_14 / price * 100
    # Map ~0.5%–8% daily ATR onto 0–100 (clamp).
    rank = max(0.0, min(100.0, (atr_pct - 0.5) / (8.0 - 0.5) * 100))
    return round(rank, 1)


def _options_flow(tech: TechnicalSnapshot, price: float | None) -> str:
    """Proxy options-flow bias from trend + vol rank (labelled as a proxy)."""
    rank = _vol_rank(tech, price)
    rank_str = f"{rank:.1f}/100" if rank is not None else "n/a"
    if tech and tech.rating == "strong":
        bias = "Strongly Bullish"
    elif tech and tech.rating == "weak":
        bias = "Bearish"
    else:
        bias = "Neutral"
    return f"{bias} (proxy — realized-vol rank: {rank_str}; no live options feed)"


def _tail_risk(tech: TechnicalSnapshot, price: float | None) -> tuple[list[ShockScenario], bool]:
    """Simulate three macro shocks. Asset move ≈ scaled by ATR%/beta-ish factor."""
    if not tech or not tech.atr_14 or not price:
        return [], True
    atr_pct = tech.atr_14 / price * 100
    # Shock → asset move heuristics (relative to the stock's own volatility).
    scenarios = [
        ("S&P 500 DROP (-5%)", -0.66 * atr_pct),
        ("VIX SPIKE (+50%)", -1.05 * atr_pct),
        ("OVERNIGHT GAP (-2X ATR)", -2.0 * atr_pct),
    ]
    out = []
    worst = 0.0
    for name, move in scenarios:
        impact = move * _PORT_WEIGHT
        out.append(ShockScenario(name=name, asset_move=round(move, 1),
                                 port_impact=round(impact, 2)))
        worst = min(worst, impact)
    passed = abs(worst) <= _TAIL_THRESHOLD
    return out, passed


def _checklist(tech: TechnicalSnapshot) -> list[ChecklistItem]:
    items = []
    if tech.ma_50 is not None:
        items.append(ChecklistItem(
            label=f"Trading above 50d SMA (${tech.ma_50:,.2f})",
            passed=bool(tech.above_50)))
    if tech.ma_200 is not None:
        items.append(ChecklistItem(
            label=f"Trading above 200d SMA (${tech.ma_200:,.2f})",
            passed=bool(tech.above_200)))
    if tech.rsi_14 is not None:
        ob = tech.rsi_14 >= 70
        items.append(ChecklistItem(
            label=(f"RSI is overbought ({tech.rsi_14:.1f})" if ob
                   else f"RSI healthy ({tech.rsi_14:.1f})"),
            passed=not ob))
    if tech.macd_hist is not None:
        pos = tech.macd_hist > 0
        items.append(ChecklistItem(
            label=("MACD Momentum is positive" if pos else "MACD Momentum is negative"),
            passed=pos))
    return items


def tactical_report(ticker: str) -> TacticalReport:
    """Build the full tactical coverage screen for `ticker`."""
    ticker = ticker.strip().upper()
    snap = get_fundamentals(ticker)
    card = score_stock(snap)
    rec, composite = verdict_from_card(card)
    setup = "BULLISH SETUP" if composite >= 65 else ("BEARISH SETUP" if composite < 45 else "NEUTRAL")
    tech = get_technicals(ticker, snap.sector)
    price = snap.price or tech.price

    checklist = _checklist(tech)
    regime, is_bull = _market_regime()
    shocks, tail_passed = _tail_risk(tech, price)
    atr = tech.atr_14
    atr_pct = round(atr / price * 100, 2) if atr and price else None

    # Entry/target/stop via ATR multiples (only meaningful with ATR + price).
    entry = target = stop = None
    if price and atr:
        entry = round(price - 0.0 * atr, 2)  # entry ~ current on signal trigger
        # If oversold-recovery is the method, entry is current price area.
        entry = round(price, 2)
        target = round(price + 1.0 * atr, 2)
        stop = round(price - 1.5 * atr, 2)

    rsi = tech.rsi_14
    signal_ready = rsi is not None and rsi <= _RSI_OVERSOLD
    signal_status = (
        f"Signal ready — RSI {rsi:.1f} at/below oversold {_RSI_OVERSOLD:.0f}"
        if signal_ready else
        f"Waiting for RSI to dip below oversold threshold {_RSI_OVERSOLD:.0f}"
        + (f" (Current RSI: {rsi:.1f})" if rsi is not None else "")
    )

    vol_note = ""
    if atr and price:
        lo = round(price - atr, 2)
        hi = round(price + atr, 2)
        band = "high" if (atr_pct or 0) >= 3 else ("moderate" if (atr_pct or 0) >= 1.5 else "low")
        vol_note = (
            f"Prevailing 14-day Average True Range (ATR) sits at ${atr:,.2f}, representing "
            f"{atr_pct:.2f}% of share price. This indicates {band} volatility, with an expected "
            f"daily trading range of ${lo:,.2f} - ${hi:,.2f}."
        )

    tactical = TacticalGuidance(
        signal_status=signal_status,
        signal_ready=signal_ready,
        tail_risk_passed=tail_passed,
        tail_risk_threshold=_TAIL_THRESHOLD,
        shocks=shocks,
        market_regime=regime,
        options_flow=_options_flow(tech, price),
        entry_price=entry, entry_method="RSI oversold recovery above 30.0",
        target_price=target, target_method="1x ATR volatility multiple",
        stop_loss=stop, stop_method="1.5x ATR volatility protection",
        atr=atr, atr_pct=atr_pct, volatility_note=vol_note,
        setup_label=setup,
    )

    long_term = _long_term(ticker, snap, price)

    return TacticalReport(
        ticker=ticker, as_of=datetime.now(timezone.utc),
        composite=composite, setup_label=setup, price=price,
        checklist=checklist, tactical=tactical, long_term=long_term,
    )


def _long_term(ticker: str, snap, price: float | None) -> LongTermStrategy:
    from tools import fmp

    q = fmp.fmp_quality(ticker) if fmp.available() else {}
    de = q.get("de_ratio")
    roe = q.get("roe")
    target = q.get("analyst_target")

    # Fair value: peer-blended via the valuation comp (median fwd P/E × EPS),
    # falling back to trailing-P/E peer median × EPS, then the analyst target.
    fair_value = None
    try:
        vr = valuation.valuation_report(ticker)
        if snap.eps:
            fwd = next((m for m in vr.metrics if m.name == "Fwd P/E"), None)
            pe = next((m for m in vr.metrics if m.name == "P/E"), None)
            peer_mult = (fwd.peer_median if fwd and fwd.peer_median else
                         (pe.peer_median if pe and pe.peer_median else None))
            if peer_mult:
                fair_value = round(peer_mult * snap.eps, 2)
    except Exception:  # noqa: BLE001
        pass
    if fair_value is None and target:  # last resort: anchor on analyst consensus
        fair_value = target

    discount = None
    if fair_value and price:
        discount = round((fair_value / price - 1) * 100, 1)  # +ve = trades below FV
    upside = None
    if target and price:
        upside = round((target / price - 1) * 100, 1)

    # Stance from discount + quality.
    if discount is not None and discount >= 10:
        stance = "Accumulate"
    elif discount is not None and discount <= -10:
        stance = "Trim / Avoid"
    else:
        stance = "Selective Accumulation"

    parts = [f"Long-term stance is {stance}."]
    if fair_value and discount is not None:
        side = "discount to" if discount >= 0 else "premium to"
        parts.append(f"The company trades at a {abs(discount):.1f}% {side} the sector-blended "
                     f"fair value of ${fair_value:,.2f}")
        quals = []
        if de is not None:
            quals.append(f"{'elevated' if de > 1.5 else 'moderate'} debt levels (D/E {de:.2f})")
        if roe is not None:
            quals.append(f"{'high' if roe > 20 else 'modest'} capital efficiency (ROE {roe:.1f}%)")
        if quals:
            parts[-1] += ", supported by " + " and ".join(quals)
        parts[-1] += "."
    if upside is not None:
        parts.append(f"A 12-month analyst consensus target suggests {upside:+.1f}% price return "
                     f"potential.")

    return LongTermStrategy(
        stance=stance, fair_value=fair_value, discount_pct=discount,
        de_ratio=de, roe=roe, analyst_target=target, analyst_upside_pct=upside,
        narrative=" ".join(parts),
    )


if __name__ == "__main__":
    import sys

    r = tactical_report(sys.argv[1] if len(sys.argv) > 1 else "IBM")
    print(f"{r.ticker} {r.composite}/100 {r.setup_label}")
    print("checklist:", [(c.label, c.passed) for c in r.checklist])
    print("tactical:", r.tactical.signal_status)
    print("long-term:", r.long_term.narrative)
