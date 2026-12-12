.PHONY: help install test lint check seed dev web dashboard mcp agents

help:  ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

install:  ## Install the locked environment with dev tools
	uv sync --extra dev

test:  ## Run the unit tests (no network, no keys)
	uv run pytest -q

lint:  ## Run ruff
	uv run ruff check .

check: lint test  ## What CI runs

seed:  ## Track 6 example tickers and score 40 taxonomy names (yfinance, no key)
	uv run python scripts/seed.py

dev: web  ## Alias for web

web:  ## ASTRA web UI + JSON API on http://127.0.0.1:8600
	./run_web.sh

dashboard:  ## Streamlit dashboard on http://127.0.0.1:8501
	./run.sh

mcp:  ## MCP server over stdio
	uv run python mcp_server/fundamentals_server.py

agents:  ## Fetch Anthropic's financial-services agents into fsi_agents/
	scripts/fetch_fsi_agents.sh
