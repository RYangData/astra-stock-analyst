# ASTRA — CX notes & roadmap (coverage-analyst lens)

How a real sell-side coverage desk thinks, applied to this product. Shipped items
are ✅; the rest is the prioritised forward path.

## Principle: every number wears its timestamp
An analyst never trusts a figure without knowing *as of when*. Freshness is a
first-class citizen, not a footnote.

### Shipped ✅
- **Two clocks per name.** `scored_at` (hourly, cheap score) vs `coverage_at`
  (the heavy thesis/peers/news build) — surfaced separately, honestly.
- **Relative "last run" everywhere** — "4 hr ago / 1 day ago / 1 week ago" via
  `freshness.js` (`ago()`), used on watchlist cards, the coverage drawer, and the
  hero universe banner.
- **Staleness colour** — green <6h, amber <24h, orange <7d, red ≥7d (`staleness()`),
  shown as a dot on cards and a chip in the drawer.
- **Contextual "Refresh now"** — the button only appears when data is stale/old,
  not when it's fresh (no nagging). In the drawer it triggers a live rebuild.
- **"Score now" path** — unscored names read "not yet scored" with a cheap
  `POST /api/score/{ticker}` to fill them in (no full coverage build).
- **Universe freshness banner** in the hero ("Universe scored 20 min ago · 74%
  covered · auto-refreshes hourly").
- **Staged build progress** — the coverage drawer shows real phases (fundamentals →
  score → peers → technicals → news → thesis) with a progress bar + checklist.
- **Scroll fix** — wheel scrolls the page; drag rotates the constellation.

## Forward path (prioritised)

1. **Per-card Refresh + bulk "Refresh stale".** A one-click refresh on each
   watchlist card, plus a header action "Refresh N stale names" that batches the
   cheap re-score. (API + freshness data already in place.)
2. **Diff-aware history.** We persist `metric_history`; surface "since you last
   looked" — score Δ, rating changes, new earnings flags — as a digest strip.
   "3 names changed rating since yesterday."
3. **Optimistic refresh.** On Refresh, keep showing the stale numbers greyed with
   a spinner overlay instead of blanking — never lose context mid-rebuild.
4. **Freshness legend / filter.** Let the user filter the watchlist by freshness
   ("show me what's stale") and sort by "oldest data first".
5. **Earnings & event awareness.** The daily harness already detects earnings;
   promote "reports in 2 days" to a prominent badge + auto-bump its refresh
   priority so coverage is fresh *before* the print.
6. **Confidence/coverage-depth indicator.** International (yfinance-only) names
   have shallower data than FMP names — show a small "data depth" meter so the
   user knows NVDA's coverage is richer than a `.SZ` name's.
7. **"What drove this" provenance.** Each soft field (thesis, backlog, guidance)
   links to its sources; each hard number to its as-of. Already partly in the
   Streamlit app — bring full provenance to the web drawer.
8. **Keyboard-first.** `/` to search a ticker, `j/k` through the watchlist,
   `r` to refresh the open name — coverage desks live on the keyboard.
9. **Alerting.** Opt-in: notify when a tracked name flips BUY↔SELL or a stale
   name auto-refreshes into a materially different score.

## Caching model (current)
- `score_cache` — one row/ticker, hourly job + on-demand `POST /api/score`.
- `coverage_cache` — full report JSON/ticker, nightly job + on-demand `?refresh=1`.
- Web reads cache-first (instant), rebuilds only on explicit Refresh.
- The hero banner + every chip read these timestamps so "last run" is always truthful.
