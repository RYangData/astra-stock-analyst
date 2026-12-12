"""Track the publicly-listed companies from the Goldman Sachs humanoid-robot supply-chain map (a public research graphic).

Adds the public names (skipping grey/private ones) to the watchlist and scores
them into the cache. International tickers (.SZ/.HK/.T/.KS/.SS/.DE) come via the
yfinance fallback since FMP Starter doesn't carry most non-US listings.

Run: python agent/add_humanoid_stocks.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# (ticker, company) — public listings only, mapped from the Goldman map.
HUMANOID_STOCKS = [
    # Makers
    ("TSLA", "Tesla"),
    ("002594.SZ", "BYD"),
    ("300750.SZ", "CATL"),
    ("002747.SZ", "Estun (Codroid)"),
    ("601238.SS", "GAC Group"),
    ("1810.HK", "Xiaomi"),
    ("XPEV", "XPeng"),
    # Foundation models / compute
    ("NVDA", "NVIDIA"),
    ("GOOGL", "Alphabet"),
    ("META", "Meta Platforms"),
    ("002230.SZ", "iFlytek"),
    ("INTC", "Intel"),
    # Actuators / motion
    ("SHA0.DE", "Schaeffler"),
    ("002050.SZ", "Sanhua Intelligent Controls"),
    ("300124.SZ", "Inovance"),
    ("601100.SS", "Hengli Hydraulic"),
    ("002979.SZ", "Leadshine"),
    ("688698.SS", "Veichi"),
    ("603728.SS", "Moons' Electric"),
    ("002896.SZ", "Zhongda Leader"),
    # Vision / sensors
    ("2498.HK", "RoboSense"),
    ("HSAI", "Hesai"),
    ("2382.HK", "Sunny Optical"),
    ("OUST", "Ouster (incl. Velodyne)"),
    ("INVZ", "Innoviz"),
    ("LAZR", "Luminar"),
    ("NOVT", "Novanta"),
    ("VPG", "Vishay Precision"),
    ("6981.T", "Murata"),
    ("6762.T", "TDK"),
    # Batteries
    ("006400.KS", "Samsung SDI"),
    ("6752.T", "Panasonic"),
]


def main() -> None:
    from datetime import datetime, timezone

    from models.schemas import CachedScore
    from store.db import connect, init_db
    from store.repositories import ScoreCacheRepo
    from tools import tracking
    from tools.coverage import verdict_from_card
    from tools.fundamentals import get_fundamentals
    from tools.scoring import score_stock

    init_db()
    conn = connect()
    repo = ScoreCacheRepo(conn)
    added = scored = failed = 0
    try:
        for ticker, name in HUMANOID_STOCKS:
            tracking.track(ticker)
            added += 1
            try:
                snap = get_fundamentals(ticker)
                if snap.price is None and snap.pe is None and snap.revenue_growth_yoy is None:
                    print(f"  {ticker:12} {name:28} tracked (no metrics available)")
                    failed += 1
                    continue
                card = score_stock(snap)
                rec, comp = verdict_from_card(card)
                repo.upsert(CachedScore(
                    ticker=ticker.upper(), composite=comp, recommendation=rec,
                    pe=snap.pe, forward_pe=snap.forward_pe, peg=snap.peg,
                    rev_growth=snap.revenue_growth_yoy, op_margin=snap.operating_margin,
                    scored_at=datetime.now(timezone.utc),
                ))
                scored += 1
                print(f"  {ticker:12} {name:28} {rec} {comp}  (${snap.price})")
            except Exception as e:  # noqa: BLE001
                print(f"  {ticker:12} {name:28} ERROR {str(e)[:40]}")
                failed += 1
    finally:
        conn.close()
    print(f"\ntracked {added}, scored {scored}, no-metrics/failed {failed}")


if __name__ == "__main__":
    main()
