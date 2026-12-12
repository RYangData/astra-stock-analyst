"""Validate the AI taxonomy's tickers — deterministic (yfinance) + web (Firecrawl).

Stage 1 (free, threaded): resolve every ticker on yfinance. Capture the REAL
longName + sector + price. Try common exchange-suffix fixes for unresolved
symbols (e.g. 9988 -> 9988.HK). Classify each ticker:
  OK        — resolves with a price and the claimed name matches the real name
  RENAMED   — resolves, but claimed name differs materially from yfinance's
              longName (catches wrong-company mappings like SES="SiFive")
  FIXED     — original symbol dead, a suffix variant resolved (keep the variant)
  DEAD      — no variant resolves with a price (delisted / acquired / private /
              hallucinated) -> dropped

Outputs a JSON report (per-ticker verdicts) so Stage 2 can web-resolve the gaps.

Usage: python agent/validate_taxonomy.py            # validate -> report
       python agent/validate_taxonomy.py --apply    # also write pruned tree
"""

from __future__ import annotations

import json
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.taxonomy import build_tree, load_tree, save_tree, thin_leaves  # noqa: E402

REPORT = ROOT / "data" / "validation" / "validation_report.json"
# Suffix variants to try when a bare symbol fails (common ADR/local listings).
_SUFFIX_TRIES = [".HK", ".TW", ".T", ".KS", ".SS", ".SZ", ".L", ".PA", ".DE", ".TWO"]


def _clean_name(s: str) -> str:
    """Normalize a company name for fuzzy comparison."""
    s = (s or "").lower()
    for junk in [
        "inc", "incorporated", "corp", "corporation", "ltd", "limited", "plc",
        "holdings", "holding", "group", "co", "company", "sa", "ag", "nv", "the",
        "technologies", "technology", "&", ",", ".", "(", ")",
    ]:
        s = s.replace(junk, " ")
    return " ".join(s.split())


def _name_match(claimed: str, real: str) -> float:
    a, b = _clean_name(claimed), _clean_name(real)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _resolve(ticker: str) -> dict | None:
    """Return {ticker, name, exch, price} if the ticker trades, else None.

    Uses history() + history_metadata, NOT .info: the quoteSummary endpoint
    behind .info is aggressively rate-limited (returns empty -> false DEAD),
    whereas the chart endpoint behind history() is reliable and is the true
    liveness oracle (does it have recent prints?). Retries on rate-limit.
    """
    import time

    import yfinance as yf

    for attempt in range(3):
        try:
            tk = yf.Ticker(ticker)
            h = tk.history(period="5d")
            if h is None or h.empty:
                return None
            md = getattr(tk, "history_metadata", {}) or {}
            return {
                "ticker": ticker,
                "name": md.get("longName") or md.get("shortName") or ticker,
                "exch": md.get("fullExchangeName"),
                "price": round(float(h["Close"].iloc[-1]), 2),
            }
        except Exception as e:  # noqa: BLE001
            if "rate" in str(e).lower() and attempt < 2:
                time.sleep(2 + attempt * 3)
                continue
            return None
    return None


def validate_ticker(ticker: str, claimed_name: str) -> dict:
    """Classify one ticker. Tries suffix fixes on failure."""
    hit = _resolve(ticker)
    if hit is None and "." not in ticker and ticker.isdigit():
        # Bare numeric (e.g. 9988) — almost certainly needs an exchange suffix.
        for suf in _SUFFIX_TRIES:
            hit = _resolve(ticker + suf)
            if hit:
                break

    if hit is None:
        return {"ticker": ticker, "claimed": claimed_name, "verdict": "DEAD"}

    score = _name_match(claimed_name, hit["name"])
    verdict = "OK" if score >= 0.5 else "RENAMED"
    out = {
        "ticker": ticker,
        "resolved_ticker": hit["ticker"],
        "claimed": claimed_name,
        "real_name": hit["name"],
        "exch": hit.get("exch"),
        "price": hit["price"],
        "name_score": round(score, 2),
        "verdict": "FIXED" if hit["ticker"] != ticker else verdict,
    }
    if hit["ticker"] != ticker:
        out["fixed_from"] = ticker
    return out


def main(apply: bool = False) -> None:
    root = load_tree("AI")
    if root is None:
        print("No AI taxonomy found.")
        return

    # Unique (ticker, claimed_name) pairs across the whole tree.
    pairs: dict[str, str] = {}
    for s in root.all_stocks:
        pairs.setdefault(s.ticker, s.name)
    print(f"Validating {len(pairs)} unique tickers via yfinance (threaded)…")

    # SERIAL with pacing — Yahoo aggressively rate-limits concurrent history()
    # calls, producing false-DEAD verdicts. Serial + ~0.6s spacing is reliable
    # (verified: zero false-deads). Any DEAD is re-confirmed once before trusting.
    results: dict[str, dict] = {}
    items = list(pairs.items())
    for done, (t, n) in enumerate(items, 1):
        r = validate_ticker(t, n)
        if r["verdict"] == "DEAD":
            time.sleep(1.0)
            r = validate_ticker(t, n)  # confirm before trusting a death
        results[t] = r
        time.sleep(0.5)
        if done % 50 == 0:
            counts_so_far = {}
            for x in results.values():
                counts_so_far[x["verdict"]] = counts_so_far.get(x["verdict"], 0) + 1
            print(f"  {done}/{len(pairs)}  {counts_so_far}")

    counts: dict[str, int] = {}
    for r in results.values():
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("\nVerdicts:", counts)

    dead = [r for r in results.values() if r["verdict"] == "DEAD"]
    renamed = [r for r in results.values() if r["verdict"] == "RENAMED"]
    print(f"\nDEAD ({len(dead)}): {[r['ticker'] for r in dead][:30]}")
    print(f"\nRENAMED/mismatch ({len(renamed)}):")
    for r in renamed[:25]:
        print(f"  {r['ticker']:10} claimed={r['claimed'][:28]!r:30} real={r['real_name'][:34]!r}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(results, indent=2))
    print(f"\nreport -> {REPORT}")

    if not apply:
        print("\n(dry run — pass --apply to prune the tree)")
        return

    # Prune: drop DEAD; apply FIXED ticker rewrites; keep OK + RENAMED
    # (RENAMED stays but is flagged — a human/web pass decides). Re-enforce >=5.
    leaves = _tree_to_leaves(root, results)
    pruned = build_tree("AI", leaves)
    thin = thin_leaves(pruned, minimum=5)
    print(f"\nAfter pruning DEAD: {pruned.leaf_count} leaves, {len(pruned.all_stocks)} stocks, "
          f"{len(thin)} now thin (<5).")
    save_tree(pruned)
    print("saved pruned tree (thin leaves will be topped up via Firecrawl in stage 2).")


def _tree_to_leaves(root, results: dict) -> list[dict]:
    """Flatten the tree back to leaf dicts, applying DEAD drops + FIXED rewrites."""
    leaves: list[dict] = []

    def walk(node) -> None:
        if node.is_leaf:
            stocks = []
            for s in node.stocks:
                r = results.get(s.ticker)
                if not r or r["verdict"] == "DEAD":
                    continue
                tk = r.get("resolved_ticker", s.ticker)
                stocks.append({"ticker": tk, "name": r.get("real_name", s.name)})
            leaves.append({"path": node.path, "description": node.description, "stocks": stocks})
        else:
            for c in node.children:
                walk(c)

    walk(root)
    return leaves


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
