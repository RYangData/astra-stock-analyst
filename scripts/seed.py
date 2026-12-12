"""Seed a local database so the UI has something to show.

Tracks a small example watchlist and scores it, plus the first N names of the
bundled AI-sector taxonomy for the constellation view. Uses FMP if FMP_API_KEY
is set, otherwise the free yfinance feed (no key; slower and rate-limited).
Nothing here is bundled market data: every number is fetched on your machine.

Usage: uv run python scripts/seed.py [--universe N]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import refresh_scores  # noqa: E402
from tools import tracking  # noqa: E402

EXAMPLE_WATCHLIST = ["NVDA", "AMD", "ASML", "MSFT", "PLTR", "AVGO"]


def main() -> None:
    universe = 40
    if "--universe" in sys.argv:
        universe = int(sys.argv[sys.argv.index("--universe") + 1])
    for t in EXAMPLE_WATCHLIST:
        tracking.track(t)
    refresh_scores.run("tracked")
    if universe:
        refresh_scores.run("all", limit=universe)


if __name__ == "__main__":
    main()
