# ASTRA Stock Analyst

A personal project exploring how far a small, well-layered codebase can take
LLM-assisted equity research. Every capability (fundamentals, a deterministic
score, relative valuation against peers, technicals, news attribution, sector
context) is a plain Python function. The same functions are exposed to a Claude
tool-use agent, to an MCP server for Claude Code, to a FastAPI backend with a
Three.js front end, and to a Streamlit dashboard. Numbers always come from market
data and fixed formulas; the model only names peers, writes the prose, and
decides which tools to call.

![The ASTRA web UI: about 990 AI-sector stocks as a 3D constellation, coloured by rating](docs/constellation.jpg)

| Coverage drawer (`/?ticker=NVDA`) | Streamlit dashboard |
|---|---|
| ![Coverage drawer for NVDA](docs/coverage-drawer.jpg) | ![Streamlit watchlist page](docs/streamlit-watchlist.jpg) |

Captured from a local run seeded with `make seed` (yfinance, no API keys), so the
LLM-written thesis and the LLM-proposed peer group are empty in the coverage view.

## What it does

- **Score any ticker** 0-100 with a bullish / neutral / bearish verdict from four
  rated dimensions (formula below).
- **Coverage report** for one name: BUY / HOLD / SELL, returns, fundamentals, a
  peer comp sheet, technicals, recent news with move attribution, sector rank,
  and a short LLM-written thesis.
- **Watchlist tracking** with a daily refresh job that stores a scored history and
  day-over-day deltas in SQLite.
- **AI-sector map**: a bundled taxonomy of about 990 listed companies in 18
  branches (`data/taxonomy/ai.json`, generated with an LLM workflow and checked by
  `agent/validate_taxonomy.py`). The web UI draws it as a 3D constellation coloured
  by score and lets you drill into any branch.
- **Chat with an analyst agent** that answers by calling the tools above.
- **Optional financial-services agents**: Anthropic's published agent definitions
  (earnings reviewer, model builder, valuation reviewer, ...) run through this
  app's tool loop with its data tools. Not bundled; see below.

## Architecture

```
Surfaces    ASTRA web (FastAPI + Three.js)   Streamlit dashboard   Claude Code / MCP clients
                 |                                  |                       |
Agents      agents/orchestrator.py  (tool-use loop, session snapshot)       |
                 |                                                          |
Tools seam  agents/capabilities.py  -> agents/toolbox.py (Claude tools)     |
                                    -> mcp_server/fundamentals_server.py ---+
                 |
Pure tools  tools/*.py   fundamentals (FMP or yfinance), scoring, valuation,
                         technicals, news, sector, coverage, llm
                 |
Store       store/  SQLite + repositories
```

Three decisions carry the design:

1. **One definition per capability.** `agents/capabilities.py` holds typed,
   documented functions. `agents/toolbox.py` builds each Claude tool definition
   from the function's signature and docstring, so the schema the model sees
   cannot drift from the code that runs. The MCP server registers the same list.
   Tool failures come back to the model as `{"error": ...}` rather than crashing
   the loop.
2. **Numbers are deterministic; prose is not.** `tools/scoring.py`,
   `technicals.compute_technicals` and `news.compute_moves` have no network or LLM
   calls and are unit-tested. LLM output is labelled as narrative and never
   substitutes for a figure.
3. **The agent starts with context, not a blank slate.** The orchestrator's first
   user turn carries a `<session_snapshot>` with today's date and the watchlist's
   latest stored scores (`agents/priming.py`), so "how is my watchlist doing"
   needs no tool calls. The system prompt and tool list stay identical across
   requests, which keeps them cacheable.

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

## Run it

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev          # or: make install
cp .env.example .env         # all values optional; see below
make seed                    # track 6 example tickers and score 40 taxonomy names
```

| Surface | Command | Address |
|---|---|---|
| ASTRA web UI + JSON API | `make web` (`./run_web.sh`) | http://127.0.0.1:8600 |
| Streamlit dashboard | `make dashboard` (`./run.sh`) | http://localhost:8501 |
| MCP server (stdio) | `make mcp`; `.mcp.json` registers it for Claude Code | |
| Analyst agent, one question | `uv run python -m agents.orchestrator "Is AMD cheap vs peers?"` | |
| Score one ticker | `uv run python -c "from agents.capabilities import score_stock; print(score_stock('NVDA'))"` | |
| Daily refresh of tracked names | `uv run python harness/daily_update.py` | |
| Re-score the taxonomy | `uv run python agent/refresh_scores.py --all` | |

Scheduling is up to you: `harness/launchd.example.plist` is a template for macOS.

### Configuration

| Variable | Purpose |
|---|---|
| `FMP_API_KEY` | [Financial Modeling Prep](https://site.financialmodelingprep.com/) market data. Optional: without it everything falls back to the free `yfinance` feed (slower, rate-limited). Read from the environment or `.env`. |
| `STOCK_ANALYST_LLM_PROVIDER` | `anthropic` (default) or `bedrock` |
| `ANTHROPIC_API_KEY` | Anthropic API credentials for the default provider |
| `AWS_REGION`, `AWS_PROFILE` | Only for `bedrock`: uses the standard AWS credential chain; install with `uv sync --extra bedrock` |
| `STOCK_ANALYST_MODEL` | Override the model (default `claude-sonnet-5-5`) |

Model settings are read from the process environment; export them or run
`set -a; source .env; set +a` first. With no model credentials the data views,
scores, charts and valuation tables still work; theses, narratives, theme scans
and chat report that the LLM is unavailable. Web search (used by theme scans and
soft-field research) is only available on the Anthropic API path.

### Claude Code sub-agents and skills

`claude-code/agents/` (fundamental analyst, thematic scanner, deep researcher,
tracker) and `claude-code/skills/` (`analyze-stock`, `scan-themes`, `track-add`,
`deep-dive`, `fmp-data`) are Claude Code definitions that drive the MCP tools.
Copy or symlink them into `.claude/` to use them.

### Financial-services agents (optional)

```bash
make agents     # clones Anthropic's financial-services repo and builds fsi_agents/
```

The agent prompts and skills are the upstream authors' work. They are not
committed here, because the copies made for this project did not carry a licence
notice. The import script copies the upstream `LICENSE` to
`fsi_agents/UPSTREAM_LICENSE`; check it before redistributing anything. When they
are not installed, the web UI shows how to add them.

## Tests

```bash
make test       # uv run pytest -q
make lint       # uv run ruff check .
```

The tests cover scoring, technicals, sector aggregation, taxonomy loading, the
store, schemas, the toolbox (schema generation, dispatch, the tool loop against a
scripted fake model), the session snapshot and provider selection. They need no
network or credentials.

## Known limits

- The scoring thresholds are hand-set and **not backtested**. A natural next step
  is a walk-forward evaluation of the composite against forward returns.
- Peer groups come from the LLM, so a relative-valuation read is only as good as
  the peer list it returns.
- `yfinance` is an unofficial feed; heavy use gets rate-limited. FMP's free and
  Starter plans do not cover most non-US listings.
- Single-user and local: the API binds to 127.0.0.1 and has no authentication.
- Nothing here is investment advice.

## Credits

- Market data: Financial Modeling Prep and Yahoo Finance via `yfinance`, fetched
  at run time; no market data is redistributed in this repo.
- Optional agents: Anthropic's financial-services agent examples (fetched, not bundled).
- `agent/add_humanoid_stocks.py` lists public companies shown on Goldman Sachs'
  published humanoid-robot supply-chain map. The tactical screen layout follows
  TickZen's.

## Licence

MIT, see [LICENSE](LICENSE).
