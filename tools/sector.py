"""Sector-wide context — how the group trades and where the name ranks.

Builds a `SectorReport` from the focal stock plus its peers (same peer set the
valuation comp uses): scores each member, ranks the focal name within the group,
and screens cheapest/dearest by PEG/forward P/E. The sector ETF's 1-week move
gives the group's direction. Every member ticker is a link target on the
coverage page.
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import FundamentalSnapshot, SectorMember, SectorReport
from tools import analyst
from tools.fundamentals import get_fundamentals
from tools.scoring import score_stock
from tools.technicals import SECTOR_ETF


def _member(snap: FundamentalSnapshot) -> SectorMember:
    card = score_stock(snap)
    return SectorMember(
        ticker=snap.ticker,
        name=snap.name,
        overall=card.overall,
        pe=snap.pe,
        forward_pe=snap.forward_pe,
        peg=snap.peg,
        revenue_growth_yoy=snap.revenue_growth_yoy,
    )


def _etf_1w_change(etf: str) -> float | None:
    import yfinance as yf

    try:
        h = yf.Ticker(etf).history(period="1mo")["Close"]
        if len(h) > 5:
            return round((float(h.iloc[-1]) / float(h.iloc[-6]) - 1) * 100, 2)
    except Exception:  # noqa: BLE001
        pass
    return None


def sector_report(ticker: str, *, max_peers: int = 6) -> SectorReport:
    """Sector context for a ticker: peer table, rank, cheap/dear screens."""
    target = get_fundamentals(ticker)
    sector_name = target.sector or "Sector"
    industry, peer_tickers = analyst._propose_peers(target, n=max_peers)

    members = [_member(target)]
    for pt in peer_tickers:
        try:
            snap = get_fundamentals(pt)
            if snap.pe or snap.forward_pe or snap.revenue_growth_yoy is not None:
                members.append(_member(snap))
        except Exception:  # noqa: BLE001
            continue

    # Rank by composite score (desc); find the focal stock's position.
    ranked = sorted(members, key=lambda m: (m.overall or 0), reverse=True)
    target_rank = next(
        (i + 1 for i, m in enumerate(ranked) if m.ticker == target.ticker), None
    )

    # Cheapest / dearest by PEG (fallback forward P/E). Lower = cheaper.
    def cheap_key(m: SectorMember) -> float:
        return m.peg if m.peg and m.peg > 0 else (m.forward_pe or 9999)

    by_cheap = sorted([m for m in members if cheap_key(m) < 9999], key=cheap_key)
    cheapest = [m.ticker for m in by_cheap[:2]]
    dearest = [m.ticker for m in reversed(by_cheap[-2:])] if len(by_cheap) >= 2 else []

    etf = SECTOR_ETF.get(sector_name)
    etf_1w = _etf_1w_change(etf) if etf else None

    rank_str = f"#{target_rank}/{len(members)}" if target_rank else "n/a"
    summary = (
        f"{sector_name}: {target.ticker} ranks {rank_str} by composite. "
        f"Cheapest: {', '.join(cheapest) or '—'}. Dearest: {', '.join(dearest) or '—'}."
    )

    return SectorReport(
        sector=sector_name,
        as_of=datetime.now(timezone.utc),
        etf=etf,
        etf_change_1w=etf_1w,
        members=ranked,
        target_rank=target_rank,
        cheapest=cheapest,
        dearest=dearest,
        summary=summary,
    )
