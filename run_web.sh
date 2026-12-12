#!/usr/bin/env bash
# Start the ASTRA web frontend (FastAPI + Three.js) on http://127.0.0.1:8600.
# Same model settings as run.sh. Binds to localhost only.
set -euo pipefail
cd "$(dirname "$0")"
: "${PORT:=8600}"
exec uv run uvicorn api.server:app --host 127.0.0.1 --port "$PORT"
