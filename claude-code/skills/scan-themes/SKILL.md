---
name: scan-themes
description: Run a thematic trades scan across sectors (default AI, tech, space) to surface current daily/weekly stock plays with thesis, catalyst, and sources. Use when the user wants trade ideas, "what's moving in X", or a candidate list to analyze.
---

# Thematic Trades Scan

Surface timely, liquid stock plays on one or more themes, grounded in current news.

## Steps

1. Call the `scan_theme` MCP tool for each requested theme (default: AI, tech, space).
2. Present results grouped by theme. For each candidate: ticker, confidence chip, one-line thesis,
   and the catalyst. Keep it scannable.
3. Offer next actions: "Analyze <ticker>" (full scorecard via /analyze-stock) or "Track <ticker>".

## Output format

```
🟢 THEME — one-line state of the theme
   TICKER  ● confidence   thesis — catalyst
   ...
▸ N candidates · pick any to analyze or track. [sources ↗]
```

## Rules

- Tickers must be real/listed; catalysts must be citable (the tool returns sources — surface them).
- Flag the single strongest play per theme. Quality over quantity.
- For a heavyweight dive on one candidate, use `/deep-dive <ticker>`.
