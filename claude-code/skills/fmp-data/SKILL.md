---
name: fmp-data
description: Pull institutional-grade financial data (real-time quotes, fundamentals, statements, ratios, technical indicators, news, SEC filings — 70k+ data points) directly via Financial Modeling Prep's MCP server. Use for any live market-data lookup the local stock-analyst tools don't already cover, or when you want raw FMP fields. Triggers on requests for specific financials, statements, ratios, peer multiples, earnings dates, or "pull the latest data for X".
---

# FMP Data (Model Context Protocol)

Financial Modeling Prep exposes its entire REST API as MCP tools through a remote
server. Once connected, the agent can call `quote`, `ratios-ttm`, `income-statement`,
`balance-sheet`, `key-metrics`, `historical-price`, technical indicators, news, and
many more — with no glue code. This is the **authoritative live data source** for the
app (the same provider `tools/fmp.py` uses for scoring).

## Connection (already wired)

`.mcp.json` registers it as a remote HTTP MCP server:

```json
"fmp": { "type": "http", "url": "https://financialmodelingprep.com/mcp?apikey=${FMP_API_KEY}" }
```

The key lives in `.env` (`FMP_API_KEY`, git-ignored). In Claude Desktop you can add the
same URL under Settings → Connectors → Add custom connector. Tools appear automatically
(discoverable) — no need to paste API docs.

## When to use FMP MCP vs the local tools

| Want… | Use |
|-------|-----|
| A full scored read / BUY-HOLD-SELL / coverage page | local `stock-analyst` tools (`coverage_report`, `score_stock`) — they already call FMP under the hood and add scoring |
| A **specific raw financial field** (e.g. exact balance-sheet line, FCF, a particular ratio, an SEC filing, a statement period) | **FMP MCP** tools directly |
| Peer multiples / EV-EBITDA / historical statements | FMP MCP (`key-metrics`, `ratios`, `income-statement`) |
| "Compare P/E of AAPL vs MSFT over 5 years" | FMP MCP `historical` + `ratios` |

Prefer the local tools for the app's own workflows (they're scored, cached, and
deterministic). Reach for FMP MCP when the user wants data the local models don't carry.

## Usage

1. Discover available tools (the MCP client lists them; names match FMP endpoints).
2. Call with the documented params — `symbol` is the common one; statements take
   `period` (annual/quarter) and `limit`.
3. Cite FMP as the source. Don't fabricate fields — if FMP returns nothing, say so.

Example asks the agent can satisfy via this server:
- "Pull NVDA's latest income statement and gross margin trend."
- "What's the debt-to-equity for TSLA vs F?"
- "Get the next earnings date and EPS estimate for ASML."

## Important: usage counts against your FMP plan

Every MCP tool call counts toward the same FMP API limits as the REST key. On a
capped plan, heavy batch use (e.g. scoring all 993 taxonomy stocks) can exhaust the
daily allowance — that bulk work runs through `agent/refresh_scores.py` with pacing,
not through interactive MCP calls. Use MCP for targeted, on-demand lookups.

## Python (custom agent) reference

```python
from fastmcp import Client
client = Client("https://financialmodelingprep.com/mcp?apikey=YOUR_KEY")
async with client:
    await client.list_tools()
    await client.call_tool("quote", {"symbol": "AAPL"})
```
