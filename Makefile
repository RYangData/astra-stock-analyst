.PHONY: install test lint seed web dashboard mcp agents

install:
	uv sync --extra dev

test:
	uv run pytest -q

lint:
	uv run ruff check .

seed:
	uv run python scripts/seed.py

web:
	./run_web.sh

dashboard:
	./run.sh

mcp:
	uv run python mcp_server/fundamentals_server.py

agents:
	scripts/fetch_fsi_agents.sh
