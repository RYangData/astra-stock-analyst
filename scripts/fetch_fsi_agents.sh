#!/usr/bin/env bash
# Fetch the financial-services agent definitions used by the "Financial Agents"
# section of the web UI. They are Anthropic's published examples and are not
# committed to this repo; read the upstream licence (copied to
# fsi_agents/UPSTREAM_LICENSE) before redistributing them.
#
# Usage: scripts/fetch_fsi_agents.sh [repo-url]
set -euo pipefail
cd "$(dirname "$0")/.."

REPO_URL="${1:-${FSI_REPO_URL:-https://github.com/anthropics/financial-services}}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git clone --depth 1 "$REPO_URL" "$TMP/repo"
uv run python agent/import_fsi_agents.py "$TMP/repo"
