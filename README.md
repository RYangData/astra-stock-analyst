# ASTRA Stock Analyst

[![CI](https://github.com/RYangData/astra-stock-analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/RYangData/astra-stock-analyst/actions/workflows/ci.yml)

A personal project: an equity-research workbench where every number comes from
market data and a fixed formula, and the LLM only names peers, writes prose and
decides which tool to call. Thirteen capabilities (fundamentals, a 0-100 score,
peer-relative valuation, technicals, news-move attribution, sector context,
watchlist tracking) are plain Python functions, exposed unchanged to a Claude
tool-use agent, an MCP server, a FastAPI + Three.js web UI and a Streamlit
dashboard.

![The ASTRA web UI: about 990 AI-sector stocks as a 3D constellation, coloured by rating](docs/constellation.jpg)

## Quickstart

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). No API keys: market data
falls back to the free `yfinance` feed.

```bash
git clone https://github.com/RYangData/astra-stock-analyst && cd astra-stock-analyst
make install     # uv sync --extra dev
make seed        # tracks 6 example tickers, scores 40 taxonomy names (about a minute)
make web         # http://127.0.0.1:8600
```

`make check` runs the lint and tests that CI runs. `make help` lists every target.
Without model credentials the scores, charts, valuation tables and watchlist all
work; the LLM-written thesis, theme scans and chat say the model is unavailable.
To turn them on, set `ANTHROPIC_API_KEY` (see [Configuration](#configuration)).

| Coverage drawer (`/?ticker=NVDA`) | Streamlit dashboard (`make dashboard`) |
|---|---|
| ![Coverage drawer for NVDA](docs/coverage-drawer.jpg) | ![Streamlit watchlist page](docs/streamlit-watchlist.jpg) |

Both captured from a `make seed` run with no keys, so the thesis and the
LLM-proposed peer group are empty.

## Architecture

```mermaid
flowchart TD
    subgraph Surfaces
        WEB["ASTRA web UI<br/>FastAPI + Three.js<br/>api/, web/"]
        ST["Streamlit dashboard<br/>app/"]
        MCPC["Claude Code / MCP clients"]
        CLI["Agent CLI<br/>python -m agents.orchestrator"]
    end
    ORCH["Orchestrator<br/>agents/orchestrator.py<br/>session snapshot"]
    FSI["Financial-services agent chats<br/>tools/fsi_agent.py"]
    LOOP["run_tool_loop<br/>agents/toolbox.py"]
    CAPS["Capabilities<br/>agents/capabilities.py<br/>13 typed, documented functions"]
    TB["Toolbox<br/>tool schemas from signatures"]
    MCPS["MCP server<br/>mcp_server/fundamentals_server.py"]
    TOOLS["Pure tools: tools/*.py<br/>scoring, valuation, technicals, news, sector, coverage"]
    DATA["Market data<br/>FMP if FMP_API_KEY, else yfinance"]
    LLM["tools/llm.py<br/>Anthropic API or Amazon Bedrock"]
    DB[("SQLite<br/>store/")]

    ST -->|chat page| ORCH
    CLI --> ORCH
    WEB -->|Agents section| FSI
    WEB --> TOOLS
    ST --> TOOLS
    ORCH --> LOOP
    FSI --> LOOP
    LOOP --> TB --> CAPS --> TOOLS
    LOOP --> LLM
    MCPC --> MCPS --> CAPS
    TOOLS --> DATA
    TOOLS --> LLM
    TOOLS --> DB
```

## Design decisions

1. **One definition per capability, schemas generated from code.**
   `agents/toolbox.py` builds each Claude tool definition from the function's
   type hints and docstring `Args:` section, and the MCP server registers the same
   `CAPABILITIES` list. The usual alternative, hand-written JSON tool schemas next
   to the code, drifts as soon as a parameter changes, and here it would have to
   be kept in step across two surfaces. `Toolbox.call` never raises: bad arguments
   or a failing data call return `{"error": ...}` (marked `is_error`) so the model
   can retry instead of the loop crashing.
2. **Numbers are deterministic; prose is labelled.** `tools/scoring.py`,
   `technicals.compute_technicals` and `news.compute_moves` take data in and make
   no network or LLM calls, so they are unit-tested exactly. Asking the model to
   rate a stock directly would be shorter to build but not reproducible or
   testable. LLM output (thesis, narratives, soft fields such as guidance) is shown
   as narrative and never replaces a figure; soft fields carry their sources.
3. **The agent starts with context, not a blank slate.** The first user turn
   carries a `<session_snapshot>` (today's date, the watchlist's latest stored
   scores; `agents/priming.py`), so "how is my watchlist doing" needs no tool call.
   Putting that state in the system prompt instead would change the prompt on every
   request and defeat prompt caching; this way the system prompt and tool list are
   byte-identical across requests.

## Scoring formula

Each dimension is rated strong / ok / weak / n.a., worth 100 / 60 / 20 / 50 points.

| Dimension | Rule | Weight |
|---|---|---|
| Valuation | PEG < 1 strong, <= 2 ok, else weak. Without PEG: forward P/E below trailing P/E is ok, otherwise weak (forward P/E < 30 or P/E < 25 when only one is known) | 30% |
| Growth | Revenue growth YoY >= 20% strong, >= 10% ok, else weak | 30% |
| Profitability | Operating margin >= 25% strong, >= 10% ok, else weak | 25% |
| Momentum | Price above both the 50- and 200-day averages strong, above one ok, neither weak | 15% |

Composite >= 70 is bullish, >= 45 neutral, else bearish.

The coverage report's BUY / HOLD / SELL (`tools/coverage.py`) re-blends four
pillars: relative valuation 30% (more multiples undervalued than overvalued vs
the peer median is strong), growth 25%, quality (profitability) 25%, technicals
20% (trend, MACD and RSI posture). BUY at >= 70, HOLD at >= 45.

**Relative valuation** (`tools/valuation.py`) compares P/E, forward P/E,
EV/EBITDA, EV/Sales and PEG with the median of real peers. A multiple within
10% of the peer median reads "in line". The LLM proposes the peer list; every
number is fetched. There is no DCF model.

## Running the other surfaces

| Surface | Command | Address |
|---|---|---|
| ASTRA web UI + JSON API | `make web` (`./run_web.sh`) | http://127.0.0.1:8600 |
| Streamlit dashboard | `make dashboard` (`./run.sh`) | http://127.0.0.1:8501 |
| MCP server (stdio) | `make mcp`; `.mcp.json` registers it for Claude Code | |
| Analyst agent, one question | `uv run python -m agents.orchestrator "Is AMD cheap vs peers?"` | |
| Score one ticker | `uv run python -c "from agents.capabilities import score_stock; print(score_stock('NVDA'))"` | |
| Daily refresh of tracked names | `uv run python harness/daily_update.py` | |
| Re-score the whole taxonomy | `uv run python agent/refresh_scores.py --all` | |

Both servers bind to 127.0.0.1. Scheduling the daily refresh is up to you;
`harness/launchd.example.plist` is a macOS template.

### Configuration

Copy `.env.example` to `.env`; every value is optional.

| Variable | Purpose |
|---|---|
| `FMP_API_KEY` | [Financial Modeling Prep](https://site.financialmodelingprep.com/) market data. Without it, `yfinance` (slower, rate-limited). Read from the environment or `.env`. |
| `STOCK_ANALYST_LLM_PROVIDER` | `anthropic` (default) or `bedrock` |
| `ANTHROPIC_API_KEY` | Credentials for the default provider |
| `AWS_REGION`, `AWS_PROFILE` | Only for `bedrock`, through the standard AWS credential chain; install with `uv sync --extra bedrock` |
| `STOCK_ANALYST_MODEL` | Model override (default `claude-sonnet-5-5`) |

Model settings are read from the process environment: export them, or run
`set -a; source .env; set +a` first. Web search (theme scans, soft-field
research) is only available on the Anthropic API path.

### Claude Code sub-agents and skills

`claude-code/agents/` (fundamental analyst, thematic scanner, deep researcher,
tracker) and `claude-code/skills/` (`analyze-stock`, `scan-themes`, `track-add`,
`deep-dive`, `fmp-data`) drive the MCP tools from Claude Code. Copy or symlink
them into `.claude/` to use them.

### Financial-services agents (optional)

`make agents` clones Anthropic's
[financial-services](https://github.com/anthropics/financial-services) repo and
builds `fsi_agents/`, so its agent definitions (earnings reviewer, model builder,
valuation reviewer, ...) run through this app's tool loop and data tools. They
are fetched rather than committed; the script copies the upstream `LICENSE` to
`fsi_agents/UPSTREAM_LICENSE`.

## Testing

- `make check` = `ruff check .` + `pytest -q`: 63 tests, run on every push and
  pull request by [CI](.github/workflows/ci.yml).
- The suite needs no network and no credentials. It covers the scoring formula,
  technicals, sector aggregation, taxonomy loading, the SQLite store, schemas,
  tool-schema generation and dispatch, the tool-use loop against a scripted fake
  model (multi-tool turns, errors, `max_tokens` cut-off), the session snapshot and
  provider selection.
- The AI-sector taxonomy (`data/taxonomy/ai.json`, about 990 companies in 18
  branches, built with an LLM workflow) is checked by `agent/validate_taxonomy.py`.
- There is no evaluation of investment quality: the score has not been
  backtested against forward returns (see below).

## Status

- Verified locally from a fresh clone with no keys: install, lint, tests (also
  with outbound network blocked), `make seed` via yfinance, the web UI and its
  JSON API, the Streamlit dashboard, the MCP server listing all 13 tools, and the
  agent CLI's clear "LLM unavailable" message.
- **Not yet verified against a live model:** the agent's tool loop with real
  Claude, theses, theme scans, the financial-services agent chats and the Bedrock
  path. These are exercised only through the scripted fake-model tests.

## Limits and next steps

- The scoring thresholds are hand-set and **not backtested**. Next step: a
  walk-forward test of the composite score against forward returns.
- Peer groups come from the LLM, so a relative-valuation read is only as good as
  the peer list. There is no DCF model.
- `yfinance` is an unofficial, rate-limited feed (2 of the 40 seed names failed to
  resolve in the last run). FMP's free and Starter plans do not cover most non-US listings.
- Single-user and local: no authentication, so do not expose the servers.
- Product notes and the UI roadmap are in [web/CX_NOTES.md](web/CX_NOTES.md).
- Nothing here is investment advice.

## Credits

- Market data: Financial Modeling Prep and Yahoo Finance via `yfinance`, fetched
  at run time; no market data is redistributed here.
- Optional agents: Anthropic's financial-services agent examples (fetched, not bundled).
- `agent/add_humanoid_stocks.py` lists public companies shown on Goldman Sachs'
  published humanoid-robot supply-chain map. The tactical screen layout follows
  TickZen's.

## Licence

MIT, see [LICENSE](LICENSE).
