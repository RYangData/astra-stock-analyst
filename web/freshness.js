// Freshness helpers — relative "last run" time + staleness colour, used on the
// watchlist, the coverage drawer, and star tooltips. One source of truth so the
// trust signal is consistent everywhere (a coverage desk lives on "as of when").

export function ago(iso) {
  if (!iso) return null;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return null;
  const s = Math.max(0, (Date.now() - then) / 1000);
  if (s < 90) return 'just now';
  const m = s / 60;
  if (m < 60) return `${Math.round(m)} min ago`;
  const h = m / 60;
  if (h < 24) return `${Math.round(h)} hr${Math.round(h) === 1 ? '' : 's'} ago`;
  const d = h / 24;
  if (d < 7) return `${Math.round(d)} day${Math.round(d) === 1 ? '' : 's'} ago`;
  const w = d / 7;
  if (w < 5) return `${Math.round(w)} week${Math.round(w) === 1 ? '' : 's'} ago`;
  return `${Math.round(d / 30)} mo ago`;
}

// 'fresh' (<6h), 'aging' (<24h), 'stale' (<7d), 'old' (>=7d), or 'none'.
export function staleness(iso) {
  if (!iso) return 'none';
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  if (h < 6) return 'fresh';
  if (h < 24) return 'aging';
  if (h < 24 * 7) return 'stale';
  return 'old';
}

const DOT = { fresh: 'var(--buy)', aging: 'var(--hold)', stale: '#ff944d', old: 'var(--sell)', none: 'var(--ink-faint)' };

// A small "● 4 hr ago · Refresh" chip. `onRefresh` wires the refresh action.
export function freshnessChip(iso, label = 'Updated') {
  const st = staleness(iso);
  const rel = ago(iso) || 'never run';
  const needs = st === 'stale' || st === 'old' || st === 'none';
  return `<span class="fresh-chip fresh-${st}">
    <i class="fdot" style="background:${DOT[st]}"></i>
    <span class="ftxt">${label} ${rel}</span>
    ${needs ? '<button class="frefresh">Refresh now</button>' : ''}
  </span>`;
}
