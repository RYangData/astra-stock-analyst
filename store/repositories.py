"""Typed repositories — the only code that touches SQL.

Repos raise NotFoundError (never return None), mirroring the helpline pattern.
Tools and agents call repos; they never open a cursor themselves.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from models.schemas import (
    AgentConversation,
    AgentMessageRow,
    CachedScore,
    CoverageReport,
    FundamentalSnapshot,
    ScanResult,
    ScoreCard,
    TrackedStock,
)
from store.db import NotFoundError


class TrackedRepo:
    """CRUD over tracked_stocks."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def add(self, stock: TrackedStock) -> TrackedStock:
        self._c.execute(
            "INSERT OR REPLACE INTO tracked_stocks(ticker, added_at, alert_on, last_update) "
            "VALUES (?,?,?,?)",
            (
                stock.ticker,
                stock.added_at.isoformat(),
                json.dumps(stock.alert_on),
                stock.last_update.isoformat() if stock.last_update else None,
            ),
        )
        self._c.commit()
        return stock

    def get(self, ticker: str) -> TrackedStock:
        row = self._c.execute(
            "SELECT * FROM tracked_stocks WHERE ticker = ?", (ticker.upper(),)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"{ticker} is not tracked")
        return self._row_to_model(row)

    def list(self) -> list[TrackedStock]:
        rows = self._c.execute("SELECT * FROM tracked_stocks ORDER BY ticker").fetchall()
        return [self._row_to_model(r) for r in rows]

    def remove(self, ticker: str) -> None:
        cur = self._c.execute("DELETE FROM tracked_stocks WHERE ticker = ?", (ticker.upper(),))
        self._c.commit()
        if cur.rowcount == 0:
            raise NotFoundError(f"{ticker} is not tracked")

    def touch(self, ticker: str, when: datetime) -> None:
        self._c.execute(
            "UPDATE tracked_stocks SET last_update = ? WHERE ticker = ?",
            (when.isoformat(), ticker.upper()),
        )
        self._c.commit()

    @staticmethod
    def _row_to_model(row: sqlite3.Row) -> TrackedStock:
        return TrackedStock(
            ticker=row["ticker"],
            added_at=datetime.fromisoformat(row["added_at"]),
            alert_on=json.loads(row["alert_on"]),
            last_update=datetime.fromisoformat(row["last_update"]) if row["last_update"] else None,
        )


class HistoryRepo:
    """Append-only metric history."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def append(self, snapshot: FundamentalSnapshot, card: ScoreCard) -> None:
        self._c.execute(
            "INSERT INTO metric_history(ticker, as_of, snapshot, scorecard, overall, verdict) "
            "VALUES (?,?,?,?,?,?)",
            (
                snapshot.ticker,
                snapshot.as_of.isoformat(),
                snapshot.model_dump_json(),
                card.model_dump_json(),
                card.overall,
                card.verdict,
            ),
        )
        self._c.commit()

    def latest(self, ticker: str) -> tuple[FundamentalSnapshot, ScoreCard]:
        row = self._c.execute(
            "SELECT snapshot, scorecard FROM metric_history WHERE ticker = ? "
            "ORDER BY as_of DESC LIMIT 1",
            (ticker.upper(),),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no history for {ticker}")
        return (
            FundamentalSnapshot.model_validate_json(row["snapshot"]),
            ScoreCard.model_validate_json(row["scorecard"]),
        )

    def history(self, ticker: str, limit: int = 90) -> list[ScoreCard]:
        rows = self._c.execute(
            "SELECT scorecard FROM metric_history WHERE ticker = ? ORDER BY as_of DESC LIMIT ?",
            (ticker.upper(), limit),
        ).fetchall()
        return [ScoreCard.model_validate_json(r["scorecard"]) for r in rows]

    def previous_overall(self, ticker: str) -> int | None:
        """The score before the most recent one — for computing daily deltas."""
        rows = self._c.execute(
            "SELECT overall FROM metric_history WHERE ticker = ? ORDER BY as_of DESC LIMIT 2",
            (ticker.upper(),),
        ).fetchall()
        return rows[1]["overall"] if len(rows) >= 2 else None


class ScanRepo:
    """Thematic scan runs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def save(self, result: ScanResult) -> None:
        self._c.execute(
            "INSERT INTO scan_results(theme, ran_at, result) VALUES (?,?,?)",
            (result.theme, result.ran_at.isoformat(), result.model_dump_json()),
        )
        self._c.commit()

    def latest(self, theme: str | None = None) -> ScanResult:
        if theme:
            row = self._c.execute(
                "SELECT result FROM scan_results WHERE theme = ? ORDER BY ran_at DESC LIMIT 1",
                (theme,),
            ).fetchone()
        else:
            row = self._c.execute(
                "SELECT result FROM scan_results ORDER BY ran_at DESC LIMIT 1"
            ).fetchone()
        if row is None:
            raise NotFoundError(f"no scan results for theme={theme}")
        return ScanResult.model_validate_json(row["result"])


class ScoreCacheRepo:
    """Latest buy-potential score per ticker (upserted). Powers sector aggregates."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def upsert(self, score: CachedScore) -> None:
        self._c.execute(
            "INSERT OR REPLACE INTO score_cache"
            "(ticker, composite, recommendation, pe, forward_pe, peg, rev_growth, op_margin, "
            "scored_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                score.ticker.upper(),
                score.composite,
                score.recommendation,
                score.pe,
                score.forward_pe,
                score.peg,
                score.rev_growth,
                score.op_margin,
                score.scored_at.isoformat(),
            ),
        )
        self._c.commit()

    def get(self, ticker: str) -> CachedScore:
        row = self._c.execute(
            "SELECT * FROM score_cache WHERE ticker = ?", (ticker.upper(),)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no cached score for {ticker}")
        return self._row(row)

    def get_many(self, tickers: list[str]) -> dict[str, CachedScore]:
        """Cached scores for a set of tickers (missing ones simply absent)."""
        if not tickers:
            return {}
        marks = ",".join("?" * len(tickers))
        rows = self._c.execute(
            f"SELECT * FROM score_cache WHERE ticker IN ({marks})",
            [t.upper() for t in tickers],
        ).fetchall()
        return {r["ticker"]: self._row(r) for r in rows}

    def all_scores(self) -> dict[str, CachedScore]:
        rows = self._c.execute("SELECT * FROM score_cache").fetchall()
        return {r["ticker"]: self._row(r) for r in rows}

    @staticmethod
    def _row(row: sqlite3.Row) -> CachedScore:
        return CachedScore(
            ticker=row["ticker"],
            composite=row["composite"],
            recommendation=row["recommendation"],
            pe=row["pe"],
            forward_pe=row["forward_pe"],
            peg=row["peg"],
            rev_growth=row["rev_growth"],
            op_margin=row["op_margin"],
            scored_at=datetime.fromisoformat(row["scored_at"]),
        )


class CoverageCacheRepo:
    """Last full CoverageReport per ticker (JSON), upserted — for instant load."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def upsert(self, report: CoverageReport) -> None:
        self._c.execute(
            "INSERT OR REPLACE INTO coverage_cache(ticker, report, built_at) VALUES (?,?,?)",
            (report.ticker.upper(), report.model_dump_json(), report.as_of.isoformat()),
        )
        self._c.commit()

    def get(self, ticker: str) -> CoverageReport:
        row = self._c.execute(
            "SELECT report FROM coverage_cache WHERE ticker = ?", (ticker.upper(),)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no cached coverage for {ticker}")
        return CoverageReport.model_validate_json(row["report"])


class AgentConvRepo:
    """Saved FSI-agent conversations + their messages (transcript history)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn

    def ensure(self, conv_id: str, slug: str, agent_name: str, title: str, now) -> None:
        """Create the conversation row if it doesn't exist yet (idempotent)."""
        existing = self._c.execute(
            "SELECT 1 FROM agent_conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        if existing:
            return
        self._c.execute(
            "INSERT INTO agent_conversations(id, slug, agent_name, title, created_at, "
            "updated_at, msg_count, pinned) VALUES (?,?,?,?,?,?,0,0)",
            (conv_id, slug, agent_name, title[:120], now.isoformat(), now.isoformat()),
        )
        self._c.commit()

    def add_message(self, conv_id: str, role: str, content: str, now) -> None:
        self._c.execute(
            "INSERT INTO agent_messages(conv_id, role, content, created_at) VALUES (?,?,?,?)",
            (conv_id, role, content, now.isoformat()),
        )
        self._c.execute(
            "UPDATE agent_conversations SET updated_at = ?, "
            "msg_count = (SELECT COUNT(*) FROM agent_messages WHERE conv_id = ?) WHERE id = ?",
            (now.isoformat(), conv_id, conv_id),
        )
        self._c.commit()

    def list(self, slug: str | None = None, limit: int = 100) -> list[AgentConversation]:
        if slug:
            rows = self._c.execute(
                "SELECT * FROM agent_conversations WHERE slug = ? "
                "ORDER BY pinned DESC, updated_at DESC LIMIT ?", (slug, limit),
            ).fetchall()
        else:
            rows = self._c.execute(
                "SELECT * FROM agent_conversations ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._conv(r) for r in rows]

    def get(self, conv_id: str) -> AgentConversation:
        row = self._c.execute(
            "SELECT * FROM agent_conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no conversation {conv_id}")
        conv = self._conv(row)
        msgs = self._c.execute(
            "SELECT role, content, created_at FROM agent_messages WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ).fetchall()
        conv.messages = [
            AgentMessageRow(role=m["role"], content=m["content"],
                            created_at=datetime.fromisoformat(m["created_at"]))
            for m in msgs
        ]
        return conv

    def set_pinned(self, conv_id: str, pinned: bool) -> None:
        self._c.execute("UPDATE agent_conversations SET pinned = ? WHERE id = ?",
                        (1 if pinned else 0, conv_id))
        self._c.commit()

    def delete(self, conv_id: str) -> None:
        self._c.execute("DELETE FROM agent_messages WHERE conv_id = ?", (conv_id,))
        self._c.execute("DELETE FROM agent_conversations WHERE id = ?", (conv_id,))
        self._c.commit()

    @staticmethod
    def _conv(row: sqlite3.Row) -> AgentConversation:
        return AgentConversation(
            id=row["id"], slug=row["slug"], agent_name=row["agent_name"],
            title=row["title"] or "",
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            msg_count=row["msg_count"], pinned=bool(row["pinned"]),
        )
