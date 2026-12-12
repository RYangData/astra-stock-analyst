# tools/ — pure, standalone functions

Every file here is a leaf capability. The contract:

- **Pure where possible.** `scoring.py` has NO I/O — no network, no LLM, no clock-dependent
  branching. Given a `FundamentalSnapshot`, `score_stock` returns the same `ScoreCard` every time.
  This is what keeps the scoring testable and what a future meta-harness optimizer would tune.
- **Isolate side effects.** Network lives in `fundamentals.py` (yfinance) and `news.py`; LLM lives
  in `llm.py`. Scoring and orchestration never call the network directly — they take snapshots in.
- **Return models, not dicts.** Functions return `models.schemas` types; the MCP layer handles
  JSON serialization. Tests assert on typed fields.
- **Independently callable.** Each function must work standalone — in a test, in the dashboard, or
  invoked by an agent for bespoke analysis. No hidden global state.

## Files

| File | Key function | Side effects |
|------|--------------|--------------|
| `fundamentals.py` | `get_fundamentals(ticker)` | network (yfinance) |
| `scoring.py` | `score_stock(snapshot)` | **none — pure** |
| `llm.py` | `complete()`, `complete_json()` | network (Anthropic/Bedrock) |
| `tracking.py` | add/remove/list tracked | store (SQLite) |
| `news.py` | `fetch_news`, `detect_earnings` | network + LLM |
| `thematic.py` | `scan_theme(sector)` | LLM + web search |

## Adding a tool

1. Write the pure function here, returning a `models.schemas` type.
2. Add a unit test in `tests/`.
3. Wrap it in `agents/capabilities.py` (typed args, docstring with `Args:`) and add it to
   `CAPABILITIES`; the orchestrator and the MCP server both pick it up.
