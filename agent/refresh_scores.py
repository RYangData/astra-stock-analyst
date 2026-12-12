"""Refresh buy-potential scores into the cache — the 'updates over time' engine.

Scores tickers (fundamentals -> scorecard -> canonical BUY/HOLD/SELL composite)
and upserts them into score_cache. The Sector Analysis page reads this cache to
colour every drill level by aggregate buy-potential + valuation tilt.

With an FMP key configured this is fast and reliable (no yfinance rate-limits),
so refreshing ALL ~993 names hourly is realistic.

Modes:
  --tracked          score only the tracked watchlist (default)
  --sector "AI/..."  score one taxonomy node's constituents (path slash-joined)
  --all              score every stock in the AI taxonomy
  --limit N          cap number scored (testing)

Run hourly via launchd, or on demand. Pacing adapts: fast on FMP, polite on yf.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from models.schemas import CachedScore  # noqa: E402
from store.db import connect, init_db  # noqa: E402
from store.repositories import ScoreCacheRepo  # noqa: E402
from tools import fmp, taxonomy, tracking  # noqa: E402
from tools.coverage import verdict_from_card  # noqa: E402
from tools.fundamentals import get_fundamentals  # noqa: E402
from tools.scoring import score_stock  # noqa: E402


def _score_one(ticker: str) -> CachedScore | None:
    # FMPLimitError propagates so run() can stop cleanly and keep what's cached.
    # Use the lean FMP path (no profile/sector call — aggregates don't need it)
    # to minimise calls/ticker against the FMP daily cap.
    if fmp.available():
        snap = fmp.get_fundamentals_fmp(ticker)
        if snap is None:
            return None  # dead/unlisted on FMP -> skip (no yfinance fallback)
    else:
        snap = get_fundamentals(ticker)
    if snap.price is None and snap.pe is None and snap.revenue_growth_yoy is None:
        return None  # dead/unresolvable ticker — skip
    card = score_stock(snap)
    rec, comp = verdict_from_card(card)
    return CachedScore(
        ticker=ticker.upper(),
        composite=comp,
        recommendation=rec,
        pe=snap.pe,
        forward_pe=snap.forward_pe,
        peg=snap.peg,
        rev_growth=snap.revenue_growth_yoy,
        op_margin=snap.operating_margin,
        scored_at=datetime.now(timezone.utc),
    )


def _safe_score(ticker: str):
    """Thread-pool worker: returns CachedScore, None (skip), or 'LIMIT' sentinel."""
    try:
        return _score_one(ticker)
    except fmp.FMPLimitError:
        return "LIMIT"
    except Exception:  # noqa: BLE001
        return None


def _targets(mode: str, arg: str | None) -> list[str]:
    if mode == "tracked":
        return [s.ticker for s in tracking.list_tracked()]
    root = taxonomy.load_tree("AI")
    if root is None:
        return []
    if mode == "all":
        return [s.ticker for s in root.all_stocks]
    if mode == "sector" and arg:
        node = taxonomy.find_node(root, arg.split("/"))
        return [s.ticker for s in node.all_stocks] if node else []
    return []


def run(mode: str = "tracked", arg: str | None = None, limit: int | None = None) -> dict:
    init_db()
    targets = _targets(mode, arg)
    # Dedupe, preserve order.
    seen, uniq = set(), []
    for t in targets:
        if t.upper() not in seen:
            seen.add(t.upper())
            uniq.append(t)
    if limit:
        uniq = uniq[:limit]

    using_fmp = fmp.available()
    print(f"Refreshing {len(uniq)} tickers via {'FMP' if using_fmp else 'yfinance'} "
          f"(mode={mode}{'/' + arg if arg else ''})")

    conn = connect()
    repo = ScoreCacheRepo(conn)
    ok = skipped = 0
    limit_hit = False

    try:
        if using_fmp:
            # Steady rate-controlled stream: ~4 workers + a submit pace keeps us
            # under FMP Starter's 300 req/min (each ticker = ~3 calls). Tickers that
            # momentarily 429 are collected and retried ONCE at the end — we never
            # re-score ones that already succeeded (which wasted calls before).
            from concurrent.futures import ThreadPoolExecutor

            def _stream(items: list[str], workers: int, submit_pace: float):
                nonlocal ok, skipped
                retry: list[str] = []
                done = 0
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    futs = {}
                    for t in items:
                        futs[ex.submit(_safe_score, t)] = t
                        time.sleep(submit_pace)
                    for fut, tk in futs.items():
                        cs = fut.result()
                        done += 1
                        if cs == "LIMIT":
                            retry.append(tk)
                        elif cs:
                            repo.upsert(cs)
                            ok += 1
                        else:
                            skipped += 1
                        if done % 100 == 0:
                            print(f"  {done}/{len(items)}  ok={ok} skipped={skipped} "
                                  f"retry={len(retry)}")
                return retry

            # ~3 calls/ticker, 0.06s submit pace, 4 workers -> ~200 calls/min (safe).
            retry = _stream(uniq, workers=4, submit_pace=0.06)
            if retry:
                print(f"retrying {len(retry)} rate-limited tickers after 60s…")
                time.sleep(60)
                still = _stream(retry, workers=2, submit_pace=0.15)
                if still:
                    print(f"⚠ {len(still)} tickers still rate-limited — rerun to finish.")
        else:
            for i, t in enumerate(uniq, 1):
                try:
                    cs = _score_one(t)
                except Exception:  # noqa: BLE001
                    cs = None
                if cs:
                    repo.upsert(cs)
                    ok += 1
                else:
                    skipped += 1
                time.sleep(0.5)
                if i % 50 == 0:
                    print(f"  {i}/{len(uniq)}  ok={ok} skipped={skipped}")
    finally:
        conn.close()

    status = "LIMIT-STOPPED" if limit_hit else "done"
    print(f"{status}: scored {ok}, skipped {skipped} of {len(uniq)}")
    return {"scored": ok, "skipped": skipped, "total": len(uniq), "limit_hit": limit_hit}


def refresh_coverage(tickers: list[str] | None = None) -> dict:
    """Rebuild + persist FULL coverage reports for tracked names (the heavy build:
    thesis + peer comps + technicals + news). Keeps the watchlist's coverage warm
    so clicking in is always instant. Serial (each build is slow + LLM-bound)."""
    from tools.coverage import coverage_report

    targets = tickers or [s.ticker for s in tracking.list_tracked()]
    print(f"Rebuilding coverage for {len(targets)} tracked names…")
    ok = failed = 0
    for i, t in enumerate(targets, 1):
        try:
            r = coverage_report(t)  # auto-persists to coverage_cache
            print(f"  {i}/{len(targets)} {t}: {r.recommendation} {r.composite}")
            ok += 1
        except Exception as e:  # noqa: BLE001 - one bad name shouldn't stop the night job
            print(f"  {i}/{len(targets)} {t}: ERROR {str(e)[:50]}")
            failed += 1
    print(f"coverage refresh done: {ok} rebuilt, {failed} failed")
    return {"rebuilt": ok, "failed": failed, "total": len(targets)}


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--coverage" in args:
        refresh_coverage()
    else:
        mode, arg, limit = "tracked", None, None
        if "--all" in args:
            mode = "all"
        elif "--sector" in args:
            mode = "sector"
            arg = args[args.index("--sector") + 1]
        if "--limit" in args:
            limit = int(args[args.index("--limit") + 1])
        run(mode, arg, limit)
