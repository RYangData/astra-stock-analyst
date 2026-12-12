"""FastAPI backend for the web frontend — JSON over the existing tools.

Reuses the same pure tools the Streamlit app and MCP server use (tracking,
coverage, sector_agg, taxonomy). Read-only endpoints power the Three.js/GSAP
site; the Streamlit app on :8501 is untouched. Serves the static web/ build at /.

Run: uv run uvicorn api.server:app --port 8600
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

app = FastAPI(title="Stock Analyst Web API", version="1.0.0")
app.add_middleware(
    # The UI is served from this app (same origin), so no cross-origin access is
    # needed. List extra origins in STOCK_ANALYST_CORS_ORIGINS (comma-separated)
    # only if you host a separate frontend.
    CORSMiddleware,
    allow_origins=[o for o in os.getenv("STOCK_ANALYST_CORS_ORIGINS", "").split(",") if o],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)

WEB_DIR = ROOT / "web"

# Sector → accent colour family for the constellation clusters.
_SECTOR_HUE = {
    "Technology": "#38bdf8",
    "Healthcare": "#34d399",
    "Financial Services": "#a78bfa",
    "Energy": "#fb923c",
    "Industrials": "#facc15",
    "Consumer Cyclical": "#f472b6",
    "Consumer Defensive": "#4ade80",
    "Communication Services": "#22d3ee",
    "Basic Materials": "#fbbf24",
    "Real Estate": "#c084fc",
    "Utilities": "#60a5fa",
}
_REC_COLOR = {"BUY": "#16f08a", "HOLD": "#f5c451", "SELL": "#ff5d6c"}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": "stock-analyst-web"}


# Period → (yfinance period, interval, label format). 1D is intraday.
_PERIODS = {
    "1d": ("1d", "5m", "%H:%M"),
    "1mo": ("1mo", "1d", "%Y-%m-%d"),
    "3mo": ("3mo", "1d", "%Y-%m-%d"),
    "6mo": ("6mo", "1d", "%Y-%m-%d"),
    "1y": ("1y", "1d", "%Y-%m-%d"),
    "ytd": ("ytd", "1d", "%Y-%m-%d"),
    "5y": ("5y", "1wk", "%Y-%m-%d"),
}


def _series(ticker: str, period: str, interval: str, tfmt: str,
            intraday: bool = False) -> dict | None:
    """One ticker's close series, rebased to % so different price scales share
    one axis. For intraday (1D) the baseline is the PREVIOUS DAY'S CLOSE — a
    "1D move" is measured vs yesterday's close, not the first bar of the session
    (rebasing to the open made a stock that gapped up look like it fell)."""
    import yfinance as yf

    try:
        tk = yf.Ticker(ticker)
        # Intraday includes pre/after-hours bars (prepost=True) so overnight moves
        # are visible; daily/weekly periods are regular-session.
        raw = tk.history(period=period, interval=interval, prepost=intraday)
        h = raw["Close"].dropna()
    except Exception:  # noqa: BLE001
        return None
    if h.empty or len(h) < 2:
        return None

    base = float(h.iloc[0])
    if intraday:
        # Use the prior daily close as the 0% baseline (correct 1D semantics).
        try:
            daily = tk.history(period="5d")["Close"].dropna()
            # last daily close strictly before the intraday session's date
            sess_date = h.index[-1].date()
            prior = [float(v) for idx, v in daily.items() if idx.date() < sess_date]
            if prior:
                base = prior[-1]
        except Exception:  # noqa: BLE001
            pass
    if base == 0:
        return None

    # Regular session in ET is 09:30–16:00; bars outside that are extended-hours.
    def _ext(idx) -> bool:
        try:
            t = idx.tz_convert("America/New_York")
            mins = t.hour * 60 + t.minute
            return mins < 9 * 60 + 30 or mins >= 16 * 60
        except Exception:  # noqa: BLE001
            return False

    pts = [{"t": idx.strftime(tfmt), "v": round((float(v) / base - 1) * 100, 2),
            "ext": _ext(idx) if intraday else False}
           for idx, v in h.items()]
    last = float(h.iloc[-1])
    return {
        "ticker": ticker.upper(),
        "points": pts,
        "change_pct": round((last / base - 1) * 100, 2),
        "last": round(last, 2),
    }


@app.get("/api/chart")
def chart(tickers: str = "", period: str = "6mo") -> dict:
    """Rebased (% from start) multi-series for the briefing chart. Always includes
    the S&P 500 and Nasdaq indices; `tickers` (comma-sep) overlays selected names.
    period='1d' returns intraday (5-minute) bars."""
    key = period if period in _PERIODS else "6mo"
    yperiod, interval, tfmt = _PERIODS[key]
    intraday = key == "1d"
    base_syms = [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq")]
    series = []
    for sym, label in base_syms:
        s = _series(sym, yperiod, interval, tfmt, intraday=intraday)
        if s:
            s["label"] = label
            s["kind"] = "index"
            series.append(s)
    for t in [x.strip().upper() for x in tickers.split(",") if x.strip()]:
        s = _series(t, yperiod, interval, tfmt, intraday=intraday)
        if s:
            s["label"] = t
            s["kind"] = "ticker"
            series.append(s)
    return {"period": key, "series": series}


@app.get("/api/extended/{ticker}")
def extended(ticker: str) -> dict:
    """Live pre/after-hours price + % vs the regular-session close, if any."""
    import yfinance as yf

    try:
        info = yf.Ticker(ticker).info or {}
    except Exception:  # noqa: BLE001
        return {"state": None}
    state = info.get("marketState")  # PRE / POST / REGULAR / CLOSED
    reg = info.get("regularMarketPrice") or info.get("currentPrice")
    pre = info.get("preMarketPrice")
    post = info.get("postMarketPrice")
    ext_price = pre if state == "PRE" else (post if state in ("POST", "POSTPOST", "CLOSED") else None)
    pct = None
    if ext_price and reg:
        pct = round((ext_price / reg - 1) * 100, 2)
    return {
        "state": state,
        "label": "PRE" if state == "PRE" else ("AFT" if ext_price else None),
        "price": round(ext_price, 2) if ext_price else None,
        "pct": pct,
        "regular": round(reg, 2) if reg else None,
    }


@app.get("/api/agents")
def fsi_agents() -> list[dict]:
    """The imported financial-services agents (for the Agents section)."""
    from tools.fsi_agent import list_agents

    return list_agents()


@app.get("/api/agents/{slug}")
def fsi_agent_detail(slug: str) -> dict:
    """One agent's full prompt + skills (for its page)."""
    from tools.fsi_agent import load_bundle

    b = load_bundle(slug)
    if not b:
        raise HTTPException(status_code=404, detail=f"unknown agent {slug}")
    # don't ship the huge skill bodies to the list view; keep names+descriptions
    return {
        "slug": b["slug"], "name": b["name"], "description": b["description"],
        "system_prompt": b["system_prompt"],
        "skills": [{"name": s["name"], "description": s["description"]} for s in b["skills"]],
    }


class AgentMessage(BaseModel):
    message: str
    session_id: str | None = None


@app.post("/api/agents/{slug}/chat")
def fsi_agent_chat(slug: str, body: AgentMessage) -> dict:
    """Multi-turn chat with an FSI agent. Pass back session_id to
    continue the conversation (e.g. answer the agent's clarifying questions)."""
    from tools.fsi_agent import chat_agent

    if not body.message.strip():
        raise HTTPException(status_code=400, detail="empty message")
    return chat_agent(slug, body.message.strip(), session_id=body.session_id)


@app.get("/api/conversations")
def conversations(slug: str | None = None) -> list[dict]:
    """Saved agent conversations (newest/pinned first), optionally filtered by agent."""
    from store.db import connect, init_db
    from store.repositories import AgentConvRepo

    init_db()
    conn = connect()
    try:
        return [
            {"id": c.id, "slug": c.slug, "agent_name": c.agent_name, "title": c.title,
             "updated_at": c.updated_at.isoformat(), "msg_count": c.msg_count,
             "pinned": c.pinned}
            for c in AgentConvRepo(conn).list(slug=slug)
        ]
    finally:
        conn.close()


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: str) -> dict:
    """Full transcript of one saved conversation."""
    from store.db import NotFoundError, connect
    from store.repositories import AgentConvRepo

    conn = connect()
    try:
        c = AgentConvRepo(conn).get(conv_id)
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    finally:
        conn.close()
    return {
        "id": c.id, "slug": c.slug, "agent_name": c.agent_name, "title": c.title,
        "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat(),
        "pinned": c.pinned,
        "messages": [{"role": m.role, "content": m.content,
                      "created_at": m.created_at.isoformat()} for m in c.messages],
    }


@app.post("/api/conversations/{conv_id}/pin")
def pin_conversation(conv_id: str, body: dict) -> dict:
    from store.db import connect
    from store.repositories import AgentConvRepo

    conn = connect()
    try:
        AgentConvRepo(conn).set_pinned(conv_id, bool(body.get("pinned", True)))
    finally:
        conn.close()
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str) -> dict:
    from store.db import connect
    from store.repositories import AgentConvRepo

    conn = connect()
    try:
        AgentConvRepo(conn).delete(conv_id)
    finally:
        conn.close()
    return {"ok": True}


@app.get("/api/why/{ticker}")
def why(ticker: str, change: float | None = None, window: str = "today") -> dict:
    """Online 'why did it move' explanation via Firecrawl web search + LLM."""
    from tools.why_moved import why_moved

    return why_moved(ticker, change_pct=change, window=window)


@app.get("/api/briefing")
def briefing() -> dict:
    """Daily market briefing: index moves + watchlist movers + an LLM summary."""
    from datetime import datetime, timezone

    import yfinance as yf

    from tools import tracking

    # Index snapshot (1D + recent trend)
    indices = []
    for sym, label in [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow")]:
        try:
            h = yf.Ticker(sym).history(period="5d")["Close"].dropna()
            if len(h) >= 2:
                d1 = (float(h.iloc[-1]) / float(h.iloc[-2]) - 1) * 100
                indices.append({"label": label, "last": round(float(h.iloc[-1]), 2),
                                "d1": round(d1, 2)})
        except Exception:  # noqa: BLE001
            continue

    # Watchlist movers (by stored score delta)
    rows = tracking.watchlist_overview()
    movers = sorted([r for r in rows if r.get("delta")], key=lambda r: abs(r["delta"]), reverse=True)[:5]
    gainers = [r for r in rows if (r.get("delta") or 0) > 0]
    fallers = [r for r in rows if (r.get("delta") or 0) < 0]

    # LLM one-paragraph summary (best-effort; grounded in the numbers above)
    summary = ""
    try:
        from tools import llm

        idx_str = "; ".join(f"{i['label']} {i['d1']:+.2f}%" for i in indices)
        mv_str = "; ".join(f"{m['ticker']} score {m['delta']:+d}" for m in movers) or "no notable moves"
        summary = llm.complete(
            "Write a 2-3 sentence daily market briefing for an investor. Indices today: "
            f"{idx_str}. Tracked-watchlist score movers: {mv_str}. Be factual, concise, no "
            "fabrication; note the overall risk tone.",
            max_tokens=260,
        )
    except Exception:  # noqa: BLE001
        summary = ""

    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "indices": indices,
        "movers": movers,
        "n_gainers": len(gainers),
        "n_fallers": len(fallers),
        "summary": summary,
    }


@app.get("/api/watchlist")
def watchlist() -> list[dict]:
    """Tracked names with rating/score/delta/metrics + two freshness clocks:
    `scored_at` (hourly score) and `coverage_at` (the heavy coverage build)."""
    from tools import sector_agg, tracking
    from tools.coverage import cached_coverage

    scores = sector_agg.load_all_scores()
    rows = tracking.watchlist_overview()
    for r in rows:
        for k in ("added_at", "last_update"):
            if r.get(k) is not None:
                r[k] = r[k].isoformat()
        t = r["ticker"].upper()
        cs = scores.get(t)
        r["scored_at"] = cs.scored_at.isoformat() if cs else None
        cov = cached_coverage(t)
        r["coverage_at"] = cov.as_of.isoformat() if cov else None
    return rows


@app.get("/api/universe")
def universe() -> dict:
    """Constellation data: every taxonomy stock as a 'star' with sector cluster,
    composite score, rating + colour. Powers the Three.js hero."""
    from tools import sector_agg, taxonomy

    root = taxonomy.load_tree("AI")
    if root is None:
        return {"sectors": [], "stars": []}
    scores = sector_agg.load_all_scores()

    # Branch (level-1 sector) index for clustering.
    branches = [c.name for c in root.children]
    branch_of: dict[str, str] = {}
    for branch in root.children:
        for s in branch.all_stocks:
            branch_of.setdefault(s.ticker.upper(), branch.name)

    stars = []
    seen = set()
    for s in root.all_stocks:
        t = s.ticker.upper()
        if t in seen:
            continue
        seen.add(t)
        cs = scores.get(t)
        branch = branch_of.get(t, "AI")
        stars.append({
            "ticker": t,
            "name": s.name,
            "sector": branch,
            "cluster": branches.index(branch) if branch in branches else 0,
            "score": cs.composite if cs else None,
            "rating": cs.recommendation if cs else None,
            "color": _REC_COLOR.get(cs.recommendation, "#5b6472") if cs else "#3a4150",
            "pe": cs.pe if cs else None,
            "peg": cs.peg if cs else None,
        })
    return {
        "sectors": [{"name": b, "index": i} for i, b in enumerate(branches)],
        "stars": stars,
        "scored": sum(1 for s in stars if s["score"] is not None),
        "total": len(stars),
    }


@app.get("/api/coverage/{ticker}")
def coverage(ticker: str, refresh: bool = False) -> dict:
    """Full coverage report — saved version instantly, or rebuilt on ?refresh=1."""
    from tools.coverage import cached_coverage, coverage_report

    r = None if refresh else cached_coverage(ticker)
    if r is None:
        try:
            r = coverage_report(ticker)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=str(e)) from e
    return r.model_dump(mode="json")


@app.post("/api/score/{ticker}")
def score_now(ticker: str) -> dict:
    """Quick re-score one ticker into the cache (cheap — no LLM/peers/news)."""
    from datetime import datetime, timezone

    from models.schemas import CachedScore
    from store.db import connect
    from store.repositories import ScoreCacheRepo
    from tools.coverage import verdict_from_card
    from tools.fundamentals import get_fundamentals
    from tools.scoring import score_stock

    try:
        snap = get_fundamentals(ticker)
        card = score_stock(snap)
        rec, comp = verdict_from_card(card)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(e)) from e
    now = datetime.now(timezone.utc)
    conn = connect()
    try:
        ScoreCacheRepo(conn).upsert(CachedScore(
            ticker=ticker.upper(), composite=comp, recommendation=rec,
            pe=snap.pe, forward_pe=snap.forward_pe, peg=snap.peg,
            rev_growth=snap.revenue_growth_yoy, op_margin=snap.operating_margin,
            scored_at=now))
    finally:
        conn.close()
    return {"ticker": ticker.upper(), "recommendation": rec, "composite": comp,
            "scored_at": now.isoformat()}


@app.get("/api/sector")
def sector(path: str = "AI") -> dict:
    """Sector node: children with colour-coded aggregates + constituents."""
    from tools import sector_agg, taxonomy

    root = taxonomy.load_tree("AI")
    if root is None:
        raise HTTPException(status_code=404, detail="no taxonomy")
    node = taxonomy.find_node(root, path.split("/")) or root
    aggs = sector_agg.aggregate_children(node)
    member = sector_agg.member_scores(node)

    def agg_json(ag) -> dict:
        if not ag:
            return {}
        return {
            "avg_composite": ag.avg_composite, "recommendation": ag.recommendation,
            "valuation_tilt": ag.valuation_tilt, "coverage_pct": ag.coverage_pct,
            "buy": ag.buy, "hold": ag.hold, "sell": ag.sell,
            "med_pe": ag.med_pe, "med_fwd_pe": ag.med_fwd_pe,
            "med_growth": ag.med_growth,
        }

    return {
        "path": node.path,
        "name": node.name,
        "is_leaf": node.is_leaf,
        "self": agg_json(aggs.get(node.name)),
        "children": [
            {"name": c.name, "path": c.path, "is_leaf": c.is_leaf,
             "n_stocks": len(c.all_stocks), "agg": agg_json(aggs.get(c.name))}
            for c in node.children
        ],
        "constituents": [
            {"ticker": s.ticker, "name": s.name,
             "score": member[s.ticker.upper()].composite if s.ticker.upper() in member else None,
             "rating": member[s.ticker.upper()].recommendation if s.ticker.upper() in member else None}
            for s in (node.stocks if node.is_leaf else node.all_stocks)
        ],
    }


@app.get("/api/status")
def status() -> dict:
    """Readiness: coverage of the universe + freshness."""
    from tools import sector_agg, taxonomy

    root = taxonomy.load_tree("AI")
    total = len(root.all_stocks) if root else 0
    s = sector_agg.cache_status(total)
    if s.get("latest"):
        s["latest"] = s["latest"].isoformat()
    return s


# Static frontend at / (mounted last so /api/* wins). No-cache so JS/CSS edits
# always reach the browser without a manual hard-refresh (the ES-module imports
# have no version hash, and browsers cache them aggressively otherwise).
class _NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp


if WEB_DIR.exists():
    app.mount("/", _NoCacheStatic(directory=str(WEB_DIR), html=True), name="web")
