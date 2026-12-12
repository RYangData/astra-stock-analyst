"""SQLite connection + schema init.

Single-file local store. The DB lives at STOCK_ANALYST_DB (default:
data/stock_analyst.db under the project root). Tables:

  tracked_stocks   — what the user tracks + alert rules
  metric_history   — append-only snapshot+score history per ticker
  scan_results     — thematic scan runs (JSON blob of candidates)
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "stock_analyst.db"


class NotFoundError(LookupError):
    """Raised by repositories when a row does not exist (never return None)."""


def db_path() -> Path:
    p = Path(os.environ.get("STOCK_ANALYST_DB", DEFAULT_DB))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def connect() -> sqlite3.Connection:
    """Open a connection with row access by name and FKs enabled."""
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


_SCHEMA = """
CREATE TABLE IF NOT EXISTS tracked_stocks (
    ticker      TEXT PRIMARY KEY,
    added_at    TEXT NOT NULL,
    alert_on    TEXT NOT NULL,          -- JSON array
    last_update TEXT
);

CREATE TABLE IF NOT EXISTS metric_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker      TEXT NOT NULL,
    as_of       TEXT NOT NULL,
    snapshot    TEXT NOT NULL,          -- JSON FundamentalSnapshot
    scorecard   TEXT NOT NULL,          -- JSON ScoreCard
    overall     INTEGER NOT NULL,
    verdict     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_history_ticker ON metric_history(ticker, as_of);

CREATE TABLE IF NOT EXISTS scan_results (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    theme       TEXT NOT NULL,
    ran_at      TEXT NOT NULL,
    result      TEXT NOT NULL           -- JSON ScanResult
);

-- Latest buy-potential score per ticker (one row per ticker, upserted).
-- Powers the sector-aggregate color coding and 'updates over time' refresh.
CREATE TABLE IF NOT EXISTS score_cache (
    ticker        TEXT PRIMARY KEY,
    composite     INTEGER NOT NULL,      -- 0-100 buy-potential
    recommendation TEXT NOT NULL,         -- BUY / HOLD / SELL
    pe            REAL,
    forward_pe    REAL,
    peg           REAL,
    rev_growth    REAL,
    op_margin     REAL,
    scored_at     TEXT NOT NULL
);

-- Last full coverage report per ticker (JSON blob, upserted). Lets the coverage
-- page show the saved version instantly on click, with a Refresh to rebuild.
CREATE TABLE IF NOT EXISTS coverage_cache (
    ticker     TEXT PRIMARY KEY,
    report     TEXT NOT NULL,            -- JSON CoverageReport
    built_at   TEXT NOT NULL
);

-- Saved FSI-agent conversations — one row per chat thread, so agent outputs are
-- browsable later. The live in-memory session holds the tool-use context for
-- CONTINUING a chat; this stores the human-readable transcript for HISTORY.
CREATE TABLE IF NOT EXISTS agent_conversations (
    id          TEXT PRIMARY KEY,        -- = the session_id
    slug        TEXT NOT NULL,           -- which agent (model-builder, …)
    agent_name  TEXT,
    title       TEXT,                    -- first user message, truncated
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    msg_count   INTEGER NOT NULL DEFAULT 0,
    pinned      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_agentconv_slug ON agent_conversations(slug, updated_at);

-- The readable turns of each conversation (user prompts + agent replies).
CREATE TABLE IF NOT EXISTS agent_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id     TEXT NOT NULL,
    role        TEXT NOT NULL,           -- 'user' | 'agent'
    content     TEXT NOT NULL,           -- markdown text of the turn
    created_at  TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES agent_conversations(id)
);
CREATE INDEX IF NOT EXISTS ix_agentmsg_conv ON agent_messages(conv_id, id);
"""


def init_db(conn: sqlite3.Connection | None = None) -> None:
    """Create tables if absent. Idempotent."""
    owns = conn is None
    conn = conn or connect()
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
    finally:
        if owns:
            conn.close()
