---
name: track-add
description: Add or remove a stock from the daily-tracked watchlist, or report what changed in tracked stocks. Use when the user wants to track/untrack a ticker or asks "what moved in my watchlist".
---

# Track / Watchlist

Manage the daily-tracked watchlist using the `stock-analyst` MCP tools.

## Steps

- **Add:** `track_stock(ticker)` — confirm back ("Now tracking PLTR; daily updates on").
- **Remove:** `untrack_stock(ticker)`.
- **Review / what changed:** `list_tracked`, then `score_stock` per ticker; lead with the movers
  (score/verdict shift, earnings due, guidance change).

## Notes

The daily harness (`harness/daily_update.py`, scheduled via launchd) refreshes history on its own.
This skill manages the list and reports; it does not run the refresh loop.

Format: `TICKER  score  Δ  verdict  — note`.
