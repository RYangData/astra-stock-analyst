---
name: deep-dive
description: Produce a fuller, multi-source, cited research brief on a single ticker — business, growth & guidance, margins, backlog, valuation vs peers, risks, and a bull/bear case. Use when the user wants depth beyond the quick scorecard.
---

# Deep Dive

A thorough, cited research brief on one company. Heavier than `/analyze-stock`.

## Steps

1. Get the hard numbers first via the `score_stock` MCP tool.
2. WebSearch + WebFetch the latest 10-Q/10-K, earnings call, and reputable coverage to cover:
   business + moat, revenue growth & **guidance**, margins / operating profit, **backlog** /
   demand, **valuation** (P/E, forward P/E, PEG vs peers), and key risks.
3. Verify every material claim against a source; cite inline as `[domain]`.

## Output (markdown)

- One-line summary + current verdict/score.
- Sections: Business · Growth & Guidance · Profitability · Backlog/Demand · Valuation · Risks.
- End with a one-line **bull case** and one-line **bear case**.

Never fabricate figures. If a number can't be sourced, say so explicitly.
