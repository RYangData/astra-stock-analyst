"""Core pydantic models — pure data, no I/O.

These are the contracts shared across every layer: tools return them, the MCP
server serializes them, the store persists them, and the dashboard renders them.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Rating = Literal["strong", "ok", "weak", "na"]
Verdict = Literal["bullish", "neutral", "bearish"]
Confidence = Literal["high", "medium", "low"]
# Sell-side style recommendation.
Recommendation = Literal["BUY", "HOLD", "SELL"]
Trend = Literal["up", "down", "sideways"]


class FundamentalSnapshot(BaseModel):
    """One point-in-time pull of fundamentals for a ticker.

    Hard fields come from yfinance; soft fields (backlog, guidance) are
    LLM-researched with citations in `sources`.
    """

    ticker: str
    as_of: datetime
    name: str | None = None
    sector: str | None = None
    price: float | None = None

    # Valuation
    pe: float | None = None
    forward_pe: float | None = None
    peg: float | None = None
    eps: float | None = None

    # Growth & profitability
    revenue_growth_yoy: float | None = None  # percent, e.g. 94.0
    operating_margin: float | None = None  # percent
    operating_income: float | None = None  # absolute (currency)

    # Momentum (from price history)
    ma_50: float | None = None
    ma_200: float | None = None
    rsi_14: float | None = None

    # Calendar
    next_earnings_date: date | None = None

    # LLM-researched soft fields
    backlog: str | None = None
    revenue_guidance: str | None = None
    sources: list[str] = Field(default_factory=list)


class MetricScore(BaseModel):
    """A single scored dimension — renders as a color chip in the dashboard."""

    name: str
    value: float | None = None
    rating: Rating = "na"
    note: str = ""


class ScoreCard(BaseModel):
    """Composite scorecard derived deterministically from a snapshot."""

    ticker: str
    as_of: datetime
    valuation: MetricScore
    growth: MetricScore
    profitability: MetricScore
    momentum: MetricScore
    overall: int = 0  # 0-100 composite
    verdict: Verdict = "neutral"
    summary: str = ""  # optional LLM narrative

    @property
    def dimensions(self) -> list[MetricScore]:
        return [self.valuation, self.growth, self.profitability, self.momentum]


class TrackedStock(BaseModel):
    """A ticker the user has chosen to track with daily updates."""

    ticker: str
    added_at: datetime
    alert_on: list[str] = Field(default_factory=lambda: ["earnings", "guidance_change"])
    last_update: datetime | None = None


class ThematicCandidate(BaseModel):
    """A single ticker surfaced by a thematic scan."""

    ticker: str
    theme: str
    sector: str
    thesis: str
    catalyst: str = ""
    confidence: Confidence = "medium"
    sources: list[str] = Field(default_factory=list)


class ScanResult(BaseModel):
    """The output of one thematic-scan run."""

    theme: str
    ran_at: datetime
    candidates: list[ThematicCandidate] = Field(default_factory=list)
    summary: str = ""


# ── Technical analysis ──────────────────────────────────────────────────────
class TechnicalSnapshot(BaseModel):
    """Technical-analysis read derived from price/volume history (pure)."""

    ticker: str
    as_of: datetime
    price: float | None = None

    # Trend
    ma_50: float | None = None
    ma_200: float | None = None
    trend: Trend = "sideways"
    golden_cross: bool = False  # 50d crossed above 200d recently
    death_cross: bool = False  # 50d crossed below 200d recently
    above_50: bool | None = None
    above_200: bool | None = None

    # Momentum / oscillators
    rsi_14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None

    # Levels
    support: float | None = None
    resistance: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None

    # Volatility
    atr_14: float | None = None  # 14-day Average True Range (absolute)

    # Relative strength (stock return minus benchmark return over ~3M)
    rs_vs_sector: float | None = None  # percentage points
    rs_vs_market: float | None = None  # percentage points
    sector_etf: str | None = None

    rating: Rating = "na"  # overall technical posture
    summary: str = ""

    @property
    def signals(self) -> list[str]:
        out: list[str] = []
        if self.golden_cross:
            out.append("golden cross")
        if self.death_cross:
            out.append("death cross")
        if self.rsi_14 is not None:
            if self.rsi_14 >= 70:
                out.append("overbought")
            elif self.rsi_14 <= 30:
                out.append("oversold")
        return out


# ── News & move attribution ─────────────────────────────────────────────────
class PriceMove(BaseModel):
    """Return + volume context over one window (1D / 1W / 1M)."""

    window: str  # "1D", "1W", "1M"
    pct_change: float | None = None
    volume_vs_avg: float | None = None  # ratio, e.g. 1.8x average
    attribution: str = ""  # LLM/news-derived 'why', cited


class NewsItem(BaseModel):
    ticker: str
    title: str
    publisher: str = ""
    link: str = ""
    published: datetime | None = None


class NewsDigest(BaseModel):
    """Move analysis (1D/1W/1M) + recent headlines for a ticker."""

    ticker: str
    as_of: datetime
    moves: list[PriceMove] = Field(default_factory=list)
    headlines: list[NewsItem] = Field(default_factory=list)
    summary: str = ""  # LLM narrative tying moves to news


# ── Relative valuation ──────────────────────────────────────────────────────
class ValuationMetric(BaseModel):
    """One valuation multiple: target vs peer median vs own history."""

    name: str  # "P/E", "Fwd P/E", "EV/EBITDA", "EV/Sales", "PEG"
    target: float | None = None
    peer_median: float | None = None
    hist_avg: float | None = None  # stock's own ~history average
    read: str = "n/a"  # undervalued / in line / overvalued


class ValuationReport(BaseModel):
    """Relative valuation: the comp sheet, front and centre."""

    ticker: str
    as_of: datetime
    industry: str = ""
    metrics: list[ValuationMetric] = Field(default_factory=list)
    peers: list[str] = Field(default_factory=list)
    rating: Rating = "na"
    summary: str = ""


# ── Sector context ──────────────────────────────────────────────────────────
class SectorMember(BaseModel):
    ticker: str
    name: str | None = None
    overall: int | None = None
    pe: float | None = None
    forward_pe: float | None = None
    peg: float | None = None
    revenue_growth_yoy: float | None = None


class SectorReport(BaseModel):
    """Sector-wide context: how the group trades and where the name ranks."""

    sector: str
    as_of: datetime
    etf: str | None = None
    etf_change_1w: float | None = None
    members: list[SectorMember] = Field(default_factory=list)
    target_rank: int | None = None  # the focal stock's rank by score
    cheapest: list[str] = Field(default_factory=list)
    dearest: list[str] = Field(default_factory=list)
    summary: str = ""


# ── Unified coverage ────────────────────────────────────────────────────────
class ReturnsBlock(BaseModel):
    """Headline return strip for the coverage header."""

    d1: float | None = None
    w1: float | None = None
    m1: float | None = None
    ytd: float | None = None
    y1: float | None = None


class CoverageReport(BaseModel):
    """The unifier — everything for one name on one page.

    Assembled by tools.coverage; powers the single-scroll Coverage Page and is
    the structured object an agent gets for full bespoke analysis of a name.
    """

    ticker: str
    as_of: datetime
    name: str | None = None
    sector: str | None = None
    price: float | None = None

    recommendation: Recommendation = "HOLD"
    composite: int = 0  # 0-100
    rating_reason: str = ""
    returns: ReturnsBlock = Field(default_factory=ReturnsBlock)

    # Sub-views (each independently useful / agent-callable)
    fundamentals: FundamentalSnapshot
    scorecard: ScoreCard
    valuation: ValuationReport | None = None
    technicals: TechnicalSnapshot | None = None
    news: NewsDigest | None = None
    sector_view: SectorReport | None = None

    thesis: str = ""


# ── Cached buy-potential score (persisted, refreshed over time) ─────────────
class CachedScore(BaseModel):
    """One ticker's latest buy-potential score — the unit sector aggregates roll up."""

    ticker: str
    composite: int  # 0-100
    recommendation: Recommendation
    pe: float | None = None
    forward_pe: float | None = None
    peg: float | None = None
    rev_growth: float | None = None
    op_margin: float | None = None
    scored_at: datetime


# ── Saved FSI-agent conversations ───────────────────────────────────────────
class AgentMessageRow(BaseModel):
    """One readable turn in a saved agent conversation."""

    role: Literal["user", "agent"]
    content: str
    created_at: datetime


class AgentConversation(BaseModel):
    """A saved agent chat thread (transcript for later browsing)."""

    id: str
    slug: str
    agent_name: str | None = None
    title: str = ""
    created_at: datetime
    updated_at: datetime
    msg_count: int = 0
    pinned: bool = False
    messages: list[AgentMessageRow] = Field(default_factory=list)


# ── Hierarchical sector taxonomy (AI → subsector → sub-subsector → stocks) ──
class TaxonomyStock(BaseModel):
    """A constituent stock at a taxonomy node."""

    ticker: str
    name: str = ""


class SectorNode(BaseModel):
    """A node in the sector tree. Recursive: a node has children OR stocks (or both).

    `path` is the full breadcrumb from the root, e.g.
    ["AI", "Semiconductors", "GPU / AI Accelerators"]. Leaf nodes carry >=5 stocks.
    """

    name: str
    path: list[str] = Field(default_factory=list)
    description: str = ""
    children: list[SectorNode] = Field(default_factory=list)
    stocks: list[TaxonomyStock] = Field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        return not self.children

    @property
    def all_stocks(self) -> list[TaxonomyStock]:
        """Every stock at or below this node (deduped by ticker)."""
        seen: dict[str, TaxonomyStock] = {}
        for s in self.stocks:
            seen.setdefault(s.ticker.upper(), s)
        for c in self.children:
            for s in c.all_stocks:
                seen.setdefault(s.ticker.upper(), s)
        return list(seen.values())

    @property
    def leaf_count(self) -> int:
        if self.is_leaf:
            return 1
        return sum(c.leaf_count for c in self.children)


# Pydantic v2 needs this for the self-referential `children` field.
SectorNode.model_rebuild()


# ── Tactical coverage screen (TickZen-style) ────────────────────────────────
class ChecklistItem(BaseModel):
    """One pass/fail line in the market-trend checklist."""

    label: str
    passed: bool


class ShockScenario(BaseModel):
    """One simulated tail-risk shock outcome."""

    name: str  # e.g. "S&P 500 DROP (-5%)"
    asset_move: float  # % move in the asset under the shock
    port_impact: float  # % portfolio impact (asset_move × assumed weight)


class TacticalGuidance(BaseModel):
    """Short-term tactical view: signal, tail-risk gating, regime, levels."""

    signal_status: str  # human sentence on the current entry signal
    signal_ready: bool
    tail_risk_passed: bool
    tail_risk_threshold: float  # % safety threshold
    shocks: list[ShockScenario] = Field(default_factory=list)
    market_regime: str
    options_flow: str  # bias sentence (proxy-derived, labeled)
    entry_price: float | None = None
    entry_method: str = ""
    target_price: float | None = None
    target_method: str = ""
    stop_loss: float | None = None
    stop_method: str = ""
    atr: float | None = None
    atr_pct: float | None = None
    volatility_note: str = ""
    setup_label: str = "NEUTRAL"  # BULLISH SETUP / NEUTRAL / BEARISH SETUP


class LongTermStrategy(BaseModel):
    """Long-term stance: fair value, quality, analyst view."""

    stance: str  # e.g. "Selective Accumulation"
    fair_value: float | None = None
    discount_pct: float | None = None  # +ve = trades below fair value
    de_ratio: float | None = None
    roe: float | None = None
    analyst_target: float | None = None
    analyst_upside_pct: float | None = None
    narrative: str = ""


class TacticalReport(BaseModel):
    """The full TickZen-style tactical coverage screen for one ticker."""

    ticker: str
    as_of: datetime
    composite: int = 0
    setup_label: str = "NEUTRAL"
    price: float | None = None
    checklist: list[ChecklistItem] = Field(default_factory=list)
    tactical: TacticalGuidance
    long_term: LongTermStrategy
