"""Investment-analyst quick-take — valuation vs peers, grounded in real data.

Mimics a sell-side analyst's snapshot: is this stock cheap or expensive versus
its industry peers, and is the profitability/growth profile good enough to
justify the multiple? The peer numbers are REAL (pulled from yfinance), so the
verdict is grounded — the LLM only (a) proposes who the peers are and (b) writes
the narrative around the computed comparison. Works without web search.

Flow:
  1. get_fundamentals(target)                      -> hard numbers
  2. LLM: name the industry + 4-6 listed peers     -> tickers
  3. get_fundamentals(each peer)                    -> real peer numbers
  4. compute peer medians + target's percentile     -> deterministic valuation read
  5. LLM: short analyst narrative around the table  -> the quick take
"""

from __future__ import annotations

from statistics import median

from models.schemas import FundamentalSnapshot
from tools import llm
from tools.fundamentals import get_fundamentals
from tools.scoring import score_stock

_PEER_SYSTEM = (
    "You are an equity research analyst. Given a company, you identify its GICS "
    "industry and its closest publicly-listed peers by business model and size. "
    "You only return real, currently-listed tickers."
)


def _propose_peers(target: FundamentalSnapshot, n: int = 5) -> tuple[str, list[str]]:
    """Ask the LLM for the industry label + peer tickers (no numbers needed)."""
    name = target.name or target.ticker
    sector = target.sector or "unknown sector"
    prompt = (
        f"Company: {name} ({target.ticker}), sector: {sector}.\n"
        f"Return ONLY JSON: {{\"industry\": string, \"peers\": [TICKER, ...]}} with up to {n} "
        f"close, currently-listed peer tickers (exclude {target.ticker} itself). "
        f"Use the primary US/most-liquid listing ticker for each."
    )
    try:
        data = llm.complete_json(prompt, system=_PEER_SYSTEM, max_tokens=400)
        industry = str(data.get("industry") or sector)
        peers = [str(t).upper().strip() for t in data.get("peers", []) if t][:n]
        peers = [p for p in peers if p != target.ticker.upper()]
        return industry, peers
    except llm.LLMError:
        return sector, []


def _med(values: list[float | None]) -> float | None:
    nums = [v for v in values if isinstance(v, (int, float))]
    return round(median(nums), 2) if nums else None


def _verdict(target_val: float | None, peer_med: float | None, *, lower_is_cheaper=True) -> str:
    """Classify target's metric vs peer median.

    For valuation multiples (lower_is_cheaper=True): undervalued / in line / overvalued.
    For higher-is-better metrics like growth/margin: above peers / in line / below peers.
    """
    if target_val is None or peer_med is None or peer_med == 0:
        return "n/a"
    ratio = target_val / peer_med
    if 0.9 <= ratio <= 1.1:
        return "in line"
    below, above = ("undervalued", "overvalued") if lower_is_cheaper else (
        "below peers",
        "above peers",
    )
    return below if ratio < 0.9 else above


def peer_comparison(ticker: str, *, max_peers: int = 5) -> dict:
    """Build the real peer comparison table + deterministic valuation reads."""
    target = get_fundamentals(ticker)
    industry, peer_tickers = _propose_peers(target, n=max_peers)

    peers: list[FundamentalSnapshot] = []
    for pt in peer_tickers:
        try:
            snap = get_fundamentals(pt)
            if snap.pe or snap.forward_pe or snap.revenue_growth_yoy is not None:
                peers.append(snap)
        except Exception:  # noqa: BLE001 - skip bad/unlisted peers
            continue

    peer_pe = _med([p.pe for p in peers])
    peer_fpe = _med([p.forward_pe for p in peers])
    peer_growth = _med([p.revenue_growth_yoy for p in peers])
    peer_margin = _med([p.operating_margin for p in peers])

    return {
        "target": target,
        "industry": industry,
        "peers": peers,
        "peer_median": {
            "pe": peer_pe,
            "forward_pe": peer_fpe,
            "revenue_growth_yoy": peer_growth,
            "operating_margin": peer_margin,
        },
        "reads": {
            "pe": _verdict(target.pe, peer_pe, lower_is_cheaper=True),
            "forward_pe": _verdict(target.forward_pe, peer_fpe, lower_is_cheaper=True),
            "growth": _verdict(target.revenue_growth_yoy, peer_growth, lower_is_cheaper=False),
            "margin": _verdict(target.operating_margin, peer_margin, lower_is_cheaper=False),
        },
    }


def quick_take(ticker: str, *, max_peers: int = 5) -> dict:
    """Full analyst quick-take: real comparison table + score + LLM narrative.

    Returns a dict the dashboard and MCP server can render directly:
        {ticker, industry, score, verdict, comparison{...}, narrative}
    """
    cmp = peer_comparison(ticker, max_peers=max_peers)
    target = cmp["target"]
    card = score_stock(target)

    # Compact, real numbers handed to the model so the prose stays grounded.
    pm = cmp["peer_median"]
    reads = cmp["reads"]
    peer_lines = "; ".join(
        f"{p.ticker} P/E {p.pe}, FwdP/E {p.forward_pe}, growth {p.revenue_growth_yoy}%, "
        f"margin {p.operating_margin}%"
        for p in cmp["peers"]
    ) or "no peer data available"

    facts = (
        f"Target {target.ticker} ({target.name}); industry {cmp['industry']}.\n"
        f"Target: P/E {target.pe}, Forward P/E {target.forward_pe}, PEG {target.peg}, "
        f"revenue growth {target.revenue_growth_yoy}%, operating margin "
        f"{target.operating_margin}%.\n"
        f"Peer medians: P/E {pm['pe']}, Forward P/E {pm['forward_pe']}, growth "
        f"{pm['revenue_growth_yoy']}%, margin {pm['operating_margin']}%.\n"
        f"Peers: {peer_lines}.\n"
        f"Computed reads vs peers: valuation P/E={reads['pe']}, fwdP/E={reads['forward_pe']}, "
        f"growth={reads['growth']}, margin={reads['margin']}.\n"
        f"Model score {card.overall}/100 ({card.verdict})."
    )
    prompt = (
        "Write a tight 4-6 sentence investment-analyst quick take using ONLY the numbers "
        "below. Cover: valuation vs peers (is it cheap/expensive and is that justified by "
        "growth + profitability?), the standout strength, the main risk, and a one-line "
        "bottom line on whether it looks undervalued, fairly valued, or expensive. Do not "
        "invent figures.\n\n" + facts
    )
    try:
        narrative = llm.complete(prompt, max_tokens=600)
    except llm.LLMError as e:
        narrative = f"(Narrative unavailable: {e}) Computed reads — {reads}."

    return {
        "ticker": target.ticker,
        "name": target.name,
        "industry": cmp["industry"],
        "score": card.overall,
        "verdict": card.verdict,
        "target": target.model_dump(mode="json"),
        "peer_median": pm,
        "reads": reads,
        "peers": [p.model_dump(mode="json") for p in cmp["peers"]],
        "narrative": narrative,
    }
