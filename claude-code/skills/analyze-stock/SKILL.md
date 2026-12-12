---
name: analyze-stock
description: Run a full fundamental analysis on one or more stock tickers and present a clean indicator summary (valuation, growth, profitability, momentum + 0-100 score and verdict). Use when the user asks to analyze, score, or evaluate a stock, or compare tickers.
---

# Analyze a Stock

Produce a fundamental-analysis summary for one or more tickers using the `stock-analyst` MCP tools.

## Steps

1. For each ticker, call the `score_stock` MCP tool (it fetches fundamentals and scores in one
   step). For raw numbers only, use `get_fundamentals`.
2. If the user cares about **backlog** or **forward guidance** and those fields are null, do a quick
   web search to fill them in — and ALWAYS cite sources. Never state a number without provenance.
3. Render the result as the indicator card below. Keep it tight and scannable.

## Output format

```
TICKER · $price · ●VERDICT · overall NN/100

VALUATION    GROWTH        PROFITABILITY   MOMENTUM
● rating     ● rating      ● rating        ● rating
<note>       <note>        <note>          <note>

Summary: 1-2 sentences on the thesis, the key risk, and what to watch.
[sources if soft fields were researched]
```

Use ● green = strong, ● amber = ok, ● red = weak, ○ = na.

## Comparing tickers

When given multiple tickers, score each and present a compact comparison table sorted by overall
score, then a one-line takeaway on the relative call.

## Notes

- Scoring is deterministic (`tools/scoring.py`) — the same snapshot always yields the same card.
- Offer next actions: "Track this" (daily updates) or "Deep-dive research" (full report).
