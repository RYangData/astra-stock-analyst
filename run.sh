#!/usr/bin/env bash
# Start the Streamlit dashboard on http://127.0.0.1:8501 (override with PORT). Binds to localhost only.
# Model access: set ANTHROPIC_API_KEY, or STOCK_ANALYST_LLM_PROVIDER=bedrock plus
# AWS_REGION and normal AWS credentials. Without either, the data views still
# work; only LLM-written text (theses, narratives, chat) is unavailable.
set -euo pipefail
cd "$(dirname "$0")"
: "${PORT:=8501}"
exec uv run streamlit run app/dashboard.py --server.headless true --server.address 127.0.0.1 --server.port "$PORT"
