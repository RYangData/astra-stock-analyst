# Stock Analyst — AI-Native Fundamental Analysis System

A modular, AI-native platform for fundamental stock analysis, daily tracking, and
thematic trade scanning. Every capability is a **pure function** in `tools/`, exposed as an
**MCP tool** (`mcp_server/fundamentals_server.py`) and consumed by both a **Streamlit
dashboard** (`app/`) and **Claude Code** (or any MCP client).

Stack: **Python 3.12 + uv**, pydantic v2, FastMCP, yfinance, Anthropic SDK, Streamlit + Plotly.

---

## Architecture (layered, AI-native)

```
Surfaces (ASTRA web · Streamlit · Claude Code / other MCP clients)
  → Orchestrator + sub-agents (agents/, claude-code/agents/)
    → MCP server (mcp_server/fundamentals_server.py)
      → Tools layer (tools/*.py — pure functions)
        → Persistence (store/ — SQLite + repos)
```

### Orchestrator agent setup

- **Capabilities are plain functions** (`agents/capabilities.py`): typed arguments, a
  docstring summary and an `Args:` section, JSON-able return. `CAPABILITIES` lists them.
- **Toolbox** (`agents/toolbox.py`) derives each Claude tool definition from the function's
  signature and docstring, so the schema can't drift from the code. `Toolbox.call` returns
  `{"error": ...}` instead of raising, so the model can correct itself. `run_tool_loop` is
  the one tool-use loop, shared by the orchestrator and the financial-services agent chats.
- **Session snapshot** (`agents/priming.py`). The first user turn starts with a
  `<session_snapshot>` block: today's date and, if any tickers are tracked, their latest
  stored scores. Watchlist questions can be answered without a tool call; the system prompt
  and tool list stay identical across requests.

The MCP server registers the same `CAPABILITIES`, so there is exactly **one** implementation
of every capability, reachable from any surface.

---

## Naming & Code Patterns

| Layer | Convention | Example |
|-------|-----------|---------|
| Python files | `snake_case` | `fundamentals.py`, `daily_update.py` |
| Pydantic models | `PascalCase` | `FundamentalSnapshot`, `ScoreCard` |
| Functions/vars | `snake_case` | `get_fundamentals`, `score_stock` |
| MCP tools | `snake_case` verb-noun | `get_fundamentals`, `score_stock` |

- **Models** (`models/schemas.py`): pure pydantic v2 `BaseModel`, no I/O. Shared by every layer.
- **Tools** (`tools/*.py`): pure functions. `scoring.py` + `technicals.compute_technicals` +
  `news.compute_moves` are deterministic (no network/LLM). Data-fetch (`fundamentals.py`) and LLM
  calls (`llm.py`) are isolated from the pure compute.
- **Coverage is the unifier** (`tools/coverage.py`): `coverage_report(ticker)` assembles
  fundamentals + relative valuation (`valuation.py`) + technicals (`technicals.py`) + news/moves
  (`news.py`) + sector (`sector.py`) into one `CoverageReport`, and lands a deterministic
  BUY/HOLD/SELL via `_recommend`. This powers the single-scroll Coverage Page and is the object an
  agent gets for full bespoke analysis. The app is **name-centric**: pick a ticker → everything for
  it is on one page; peers/sector members link to their own coverage.
- **Capabilities** wrap tools 1:1; docstring is the spec; return `model_dump(mode="json")` dicts.
- **LLM** goes through `tools/llm.py` only — never instantiate an SDK client elsewhere. Provider
  (`STOCK_ANALYST_LLM_PROVIDER`) and model (`STOCK_ANALYST_MODEL`) come from the environment.

---

## Build & Validation

| Step | Command |
|------|---------|
| Install | `uv sync --extra dev` |
| Tests | `uv run pytest -q` |
| Lint | `uv run ruff check .` |
| Run MCP server | `uv run python mcp_server/fundamentals_server.py` |
| Run dashboard | `uv run streamlit run app/dashboard.py` |
| Daily update (manual) | `uv run python harness/daily_update.py` |

---

## Hard Rules

- `tools/scoring.py` stays **pure & deterministic** — given a snapshot, output never varies.
  All scoring tests in `tests/test_scoring.py` must keep passing.
- All LLM access flows through `tools/llm.py`. Soft fields (backlog, guidance) MUST carry
  `sources` citations — never present LLM-sourced numbers without provenance.
- The directory is `mcp_server/`, NOT `mcp/` — a local `mcp/` would shadow the installed
  FastMCP package. Do not rename it back.
- Use `uv run <cmd>` so the locked environment is used.

---

## On-Demand Context

| Load when... | Read |
|--------------|------|
| Editing tools | `tools/CLAUDE.md` |
| Adding a sub-agent | `claude-code/agents/*.md` (copy or symlink into `.claude/`) |
| Working on daily updates | `harness/daily_update.py` docstring |
