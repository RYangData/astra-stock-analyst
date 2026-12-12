#!/usr/bin/env bash
# Start the Streamlit dashboard on :8501 (override with PORT).
# Model access: set ANTHROPIC_API_KEY, or STOCK_ANALYST_LLM_PROVIDER=bedrock plus
# AWS_REGION and normal AWS credentials. Without either, the data views still
# work; only LLM-written text (theses, narratives, chat) is unavailable.
set -euo pipefail
cd "$(dirname "$0")"
: "${PORT:=8501}"
exec uv run streamlit run app/dashboard.py --server.headless true --server.port "$PORT"
