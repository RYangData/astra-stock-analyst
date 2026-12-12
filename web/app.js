// ASTRA — app orchestration: API, GSAP choreography, watchlist, sectors, drawer.
import { Constellation } from '/constellation.js';
import { ago, staleness, freshnessChip } from '/freshness.js';
import { BriefingChart } from '/chart.js';

const FDOT = { fresh: 'var(--buy)', aging: 'var(--hold)', stale: '#ff944d', old: 'var(--sell)', none: 'var(--ink-faint)' };

const API = '';  // same origin
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const fmt = (v, suf = '', dp = 1) =>
  v == null || Number.isNaN(v) ? '—' : (typeof v === 'number' ? v.toFixed(dp) : v) + suf;
const money = (v) => v == null ? '—' : '$' + Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });

async function api(path, method = 'GET') {
  const r = await fetch(API + path, { method });
  if (!r.ok) throw new Error(`${path} → ${r.status}`);
  return r.json();
}

// ── Custom cursor ──
const cursor = $('#cursor');
addEventListener('pointermove', (e) => {
  if (window.gsap) gsap.to(cursor, { x: e.clientX, y: e.clientY, duration: 0.18, ease: 'power2.out' });
  else { cursor.style.left = e.clientX + 'px'; cursor.style.top = e.clientY + 'px'; }
});
addEventListener('pointerover', (e) => {
  const hot = e.target.closest('a, .card, .sector-card, .dclose, .peers a, .crumbs a');
  cursor.classList.toggle('big', !!hot);
});

// ── Boot ──
let constellation;
async function boot() {
  // Loader progress (fake-smooth while the universe fetch runs)
  const bar = $('#loadbar'), pct = $('#loadpct');
  let p = 0;
  const tick = setInterval(() => {
    p = Math.min(p + Math.random() * 14, 92);
    bar.style.width = p + '%';
    pct.textContent = `MAPPING THE UNIVERSE · ${Math.round(p)}%`;
  }, 180);

  let uni;
  try {
    uni = await api('/api/universe');
  } catch {
    uni = { sectors: [], stars: [], scored: 0, total: 0 };
  }

  // Build 3D
  constellation = new Constellation($('#scene'), { onSelect: (st) => openCoverage(st.ticker) });
  constellation.build(uni);

  // Hero stats
  $('#s-stars').textContent = uni.total.toLocaleString();
  $('#s-scored').textContent = uni.scored.toLocaleString();
  $('#s-sectors').textContent = uni.sectors.length;

  // Universe freshness banner (latest score across the map)
  api('/api/status').then((s) => {
    const cue = $('#freshcue');
    if (cue && s.latest) {
      const st = staleness(s.latest);
      cue.innerHTML = `<i style="background:${FDOT[st]}"></i> Universe scored ${ago(s.latest)} · ${s.coverage_pct}% covered · auto-refreshes hourly`;
    }
  }).catch(() => {});

  clearInterval(tick);
  bar.style.width = '100%';
  pct.textContent = 'UNIVERSE MAPPED · 100%';

  // Finish loader → reveal hero
  setTimeout(() => {
    if (window.gsap) {
      gsap.to('#loader', { opacity: 0, duration: 0.8, onComplete: () => $('#loader').style.display = 'none' });
      gsap.fromTo('.hero .reveal',
        { opacity: 0, y: 30 },
        { opacity: 1, y: 0, duration: 1.1, stagger: 0.12, ease: 'power3.out', delay: 0.2 });
    } else {
      $('#loader').style.display = 'none';
    }
    setupScroll();
  }, 500);

  // Load the data sections
  loadBriefing();
  initChart();
  loadWatchlist();
  loadSector(['AI']);
  loadAgents();

  // Deep link: /?ticker=NVDA opens that name's coverage drawer.
  const deep = new URLSearchParams(location.search).get('ticker');
  // Opened after the loader has faded out.
  if (deep && /^[A-Za-z0-9.\-]{1,12}$/.test(deep)) setTimeout(() => {
    $('#loader').style.display = 'none';
    openCoverage(deep.toUpperCase());
  }, 1800);
}

// ── Financial-services agents (optional; fetched by scripts/fetch_fsi_agents.sh) ──
const AGENT_ICON = {
  'pitch-agent': '📊', 'meeting-prep-agent': '🤝', 'market-researcher': '🔬',
  'earnings-reviewer': '📑', 'model-builder': '🧮', 'valuation-reviewer': '⚖️',
  'gl-reconciler': '🧾', 'month-end-closer': '📆', 'statement-auditor': '🔍',
  'kyc-screener': '🛡️',
};

async function loadAgents() {
  const grid = $('#agents-grid');
  let agents = [];
  try { agents = await api('/api/agents'); } catch { return; }
  if (!agents.length) {
    grid.innerHTML = '<p class="agents-intro">Not installed. Run <code>scripts/fetch_fsi_agents.sh</code> to add them.</p>';
    return;
  }
  grid.innerHTML = agents.map((a) => `
    <div class="agent-card reveal" data-slug="${a.slug}">
      <div class="agent-ic">${AGENT_ICON[a.slug] || '🤖'}</div>
      <div class="agent-nm">${a.name.replace(/-/g, ' ')}</div>
      <div class="agent-desc">${a.description}</div>
      <div class="agent-meta">${a.n_skills} skills · ${a.skills.slice(0, 3).join(' · ')}${a.skills.length > 3 ? ' …' : ''}</div>
      <div class="agent-run">Run agent →</div>
    </div>`).join('');
  $$('.agent-card', grid).forEach((c) => c.addEventListener('click', () => openAgent(c.dataset.slug)));
}

let _agentSlug = null;
let _agentSession = null;  // server-side conversation id for the open agent

async function openAgent(slug) {
  _agentSlug = slug;
  _agentSession = null;
  drawer.classList.add('open', 'wide');  // agents get a wide panel for models/tables
  dwrap.innerHTML = '<div class="dloading">Loading agent…</div>';
  let a;
  try { a = await api(`/api/agents/${slug}`); }
  catch (e) { dwrap.innerHTML = `<div class="dloading">Could not load ${slug}: ${e.message}</div>`; return; }
  dwrap.innerHTML = `
    <div class="dhead">
      <div class="tkr">${AGENT_ICON[slug] || '🤖'} FINANCIAL-SERVICES AGENT</div>
      <h3>${a.name.replace(/-/g, ' ')}</h3>
      <p style="color:var(--ink-dim);font-size:14px;line-height:1.6">${a.description}</p>
      <div class="agent-toolbar">
        <button class="agent-newbtn" id="agent-new">＋ New chat</button>
        <details class="agent-hist" id="agent-hist"><summary>🕘 Saved chats</summary>
          <div class="hist-list" id="hist-list"><span class="dloading">loading…</span></div>
        </details>
        <details class="agent-skills"><summary>${a.skills.length} skills</summary>
          <div class="peers" style="margin-top:10px">${a.skills.map((s) => `<span title="${(s.description||'').replace(/"/g,'')}">${s.name}</span>`).join('')}</div>
        </details>
      </div>
    </div>
    <div class="agent-thread" id="agent-thread"></div>
    <div class="agent-composer">
      <textarea id="agent-task" class="agent-task" rows="2" placeholder="${_agentPlaceholder(slug)}"></textarea>
      <button id="agent-go" class="agent-go-btn">▸ Send</button>
    </div>`;
  $('#agent-new').addEventListener('click', () => openAgent(slug));
  $('#agent-hist').addEventListener('toggle', (e) => { if (e.target.open) loadAgentHistory(slug); });
  $('#agent-go').addEventListener('click', sendAgentMessage);
  $('#agent-task').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAgentMessage(); }
  });
  $('#agent-task').focus();
}

function _agentPlaceholder(slug) {
  return {
    'market-researcher': 'e.g. Primer on the AI semiconductor sector — key players + theme ideas',
    'earnings-reviewer': 'e.g. Review NVDA latest quarter and draft a coverage note',
    'pitch-agent': 'e.g. Pitch strategic alternatives for ASML',
    'model-builder': 'e.g. Build a DCF for NVDA (Enter to send · it may ask questions — just reply)',
    'meeting-prep-agent': 'e.g. Prep pack for a meeting with a semiconductor-focused PM',
  }[slug] || 'Message the agent…  (Enter to send, Shift+Enter for newline)';
}

function _appendBubble(role, html) {
  const thread = $('#agent-thread');
  const b = document.createElement('div');
  b.className = `bubble bubble-${role}`;
  b.innerHTML = html;
  thread.appendChild(b);
  b.scrollIntoView({ behavior: 'smooth', block: 'end' });
  return b;
}

async function sendAgentMessage() {
  const ta = $('#agent-task');
  const msg = ta.value.trim();
  if (!msg) return;
  const btn = $('#agent-go');
  ta.value = '';
  _appendBubble('user', mdToHtml(msg));
  const thinking = _appendBubble('agent',
    `<div class="agent-running"><span class="spin"></span> ${_agentSlug.replace(/-/g,' ')} is thinking…</div>`);
  btn.disabled = true; ta.disabled = true;
  let r;
  try {
    r = await fetch(`/api/agents/${_agentSlug}/chat`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: msg, session_id: _agentSession }),
    }).then((x) => x.json());
  } catch (e) {
    thinking.innerHTML = `<span style="color:var(--sell)">Error: ${e.message}</span>`;
    btn.disabled = false; ta.disabled = false; return;
  }
  _agentSession = r.session_id || _agentSession;
  thinking.className = 'bubble bubble-agent';
  thinking.innerHTML = `<div class="agent-output">${mdToHtml(r.reply || '(no reply)')}</div>`;
  btn.disabled = false; ta.disabled = false; ta.focus();
}

// ── Saved agent conversations ──
function _timeAgo(iso) { return ago(iso) || ''; }

async function loadAgentHistory(slug) {
  const box = $('#hist-list');
  let convs = [];
  try { convs = await api(`/api/conversations?slug=${slug}`); }
  catch { box.innerHTML = '<span class="dloading">none</span>'; return; }
  if (!convs.length) { box.innerHTML = '<span class="dloading">No saved chats yet.</span>'; return; }
  box.innerHTML = convs.map((c) => `
    <div class="hist-item" data-id="${c.id}">
      <div class="hist-main">
        <div class="hist-title">${c.pinned ? '📌 ' : ''}${(c.title || '(untitled)').replace(/</g,'&lt;')}</div>
        <div class="hist-meta">${c.msg_count} msgs · ${_timeAgo(c.updated_at)}</div>
      </div>
      <span class="hist-del" data-del="${c.id}" title="delete">✕</span>
    </div>`).join('');
  $$('.hist-item', box).forEach((el) => el.addEventListener('click', (e) => {
    if (e.target.dataset.del) return;  // handled below
    openConversation(el.dataset.id);
  }));
  $$('[data-del]', box).forEach((x) => x.addEventListener('click', async (e) => {
    e.stopPropagation();
    await fetch(`/api/conversations/${x.dataset.del}`, { method: 'DELETE' });
    loadAgentHistory(slug);
  }));
}

async function openConversation(convId) {
  let c;
  try { c = await api(`/api/conversations/${convId}`); }
  catch (e) { return; }
  // Render the saved transcript into the thread; reusing the same session id
  // means the next message CONTINUES this conversation if its live context is
  // still in memory (else it starts fresh but stays under the same saved thread).
  _agentSlug = c.slug;
  _agentSession = c.id;
  const thread = $('#agent-thread');
  thread.innerHTML = '';
  for (const m of c.messages) _appendBubble(m.role, mdToHtml(m.content));
  // close the history dropdown
  const h = $('#agent-hist'); if (h) h.open = false;
}

// Markdown → HTML: headings, bold/code, lists, hr, and real GitHub-style tables.
function mdToHtml(md) {
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const inline = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>');
  const cells = (ln) => ln.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  const isRow = (ln) => /\|/.test(ln) && /^\s*\|?.*\|/.test(ln);
  const isSep = (ln) => /^\s*\|?[\s:|-]+\|?\s*$/.test(ln) && ln.includes('-');

  const lines = md.split('\n');
  let html = '', inUl = false;
  const closeUl = () => { if (inUl) { html += '</ul>'; inUl = false; } };

  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i];
    // table block: a row followed by a |---| separator
    if (isRow(ln) && i + 1 < lines.length && isSep(lines[i + 1])) {
      closeUl();
      const header = cells(ln);
      i += 2; // skip header + separator
      let rows = '';
      while (i < lines.length && isRow(lines[i]) && !isSep(lines[i])) {
        rows += '<tr>' + cells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join('') + '</tr>';
        i++;
      }
      i--; // step back; for-loop will ++
      html += `<div class="md-tablewrap"><table class="md-table"><thead><tr>`
        + header.map((c) => `<th>${inline(c)}</th>`).join('') + `</tr></thead><tbody>${rows}</tbody></table></div>`;
      continue;
    }
    if (/^\s*---+\s*$/.test(ln) || /^\s*___+\s*$/.test(ln)) { closeUl(); html += '<hr/>'; continue; }
    if (/^### /.test(ln)) { closeUl(); html += `<h5>${inline(ln.slice(4))}</h5>`; }
    else if (/^## /.test(ln)) { closeUl(); html += `<h4>${inline(ln.slice(3))}</h4>`; }
    else if (/^# /.test(ln)) { closeUl(); html += `<h3>${inline(ln.slice(2))}</h3>`; }
    else if (/^\s*[-*] /.test(ln)) { if (!inUl) { html += '<ul>'; inUl = true; } html += `<li>${inline(ln.replace(/^\s*[-*] /, ''))}</li>`; }
    else { closeUl(); if (ln.trim()) html += `<p>${inline(ln)}</p>`; }
  }
  closeUl();
  return html;
}

// ── Daily Briefing ──
async function loadBriefing() {
  let b;
  try { b = await api('/api/briefing'); } catch { return; }
  $('#br-asof').textContent = 'as of ' + (ago(b.as_of) || 'today');

  $('#idx-row').innerHTML = b.indices.map((i) => {
    const up = (i.d1 ?? 0) >= 0;
    return `<div class="idx-cell">
      <div class="il">${i.label}</div>
      <div class="iv">${i.last.toLocaleString()}</div>
      <div class="ic" style="color:${up ? 'var(--buy)' : 'var(--sell)'}">${up ? '▲' : '▼'} ${Math.abs(i.d1).toFixed(2)}%</div>
    </div>`;
  }).join('');

  $('#brief-summary').innerHTML = b.summary
    ? `<span class="ai-tag">🤖 AI briefing</span> ${b.summary}`
    : '<span class="dloading">Summary unavailable (LLM offline).</span>';

  const mv = (arr, dir) => arr.length
    ? arr.map((m) => `<a class="mvr" data-tkr="${m.ticker}">${m.ticker} <b style="color:${dir>0?'var(--buy)':'var(--sell)'}">${m.delta>0?'+':''}${m.delta}</b></a>`).join('')
    : '<span style="color:var(--ink-faint)">none</span>';
  const gain = b.movers.filter((m) => m.delta > 0), fall = b.movers.filter((m) => m.delta < 0);
  $('#brief-movers').innerHTML =
    `<div class="mv-grp"><span class="mv-h">▲ ${b.n_gainers} up</span> ${mv(gain, 1)}</div>
     <div class="mv-grp"><span class="mv-h">▼ ${b.n_fallers} down</span> ${mv(fall, -1)}</div>`;
  $$('.mvr', $('#brief-movers')).forEach((a) => a.addEventListener('click', () => openCoverage(a.dataset.tkr)));
}

// ── Briefing chart (indices + selectable tickers, rebased %) ──
let chart, chartTickers = [], chartPeriod = '6mo';
function initChart() {
  chart = new BriefingChart($('#chart-canvas'), $('#chart-legend'));
  refreshChart();

  $$('#periods button').forEach((b) => b.addEventListener('click', () => {
    $$('#periods button').forEach((x) => x.classList.remove('on'));
    b.classList.add('on'); chartPeriod = b.dataset.p; refreshChart();
  }));

  const add = $('#chart-add');
  add.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const t = add.value.trim().toUpperCase();
    if (t && !chartTickers.includes(t)) {
      chartTickers.push(t); add.value = '';
      refreshChart().then(() => whyMoved(t));  // online "why it moved" on add
    }
  });
}

// Online "why did it move" via Firecrawl — shown when a ticker is added.
async function whyMoved(ticker) {
  const box = $('#why-box');
  // find this ticker's change% from the current chart series
  const s = (chart && chart.series || []).find((x) => x.label === ticker);
  if (!s) return;  // didn't resolve — chip already shows "no data"
  const chg = s.change_pct;
  const period = chartPeriod === '1d' ? 'today' : `over the ${chartPeriod}`;
  box.style.display = 'block';
  box.innerHTML = `<div class="why-row"><b>${ticker}</b>
    <span style="color:${chg>=0?'var(--buy)':'var(--sell)'}">${chg>=0?'+':''}${chg}% ${chartPeriod==='1d'?'today':chartPeriod}</span>
    <span class="why-load">· searching the web for what moved it…</span></div>`;
  let d;
  try { d = await api(`/api/why/${ticker}?change=${chg}&window=${encodeURIComponent(period)}`); }
  catch { box.innerHTML = ''; return; }
  const src = (d.sources || []).slice(0, 3)
    .map((x) => `<a href="${x.url}" target="_blank">${(x.title || x.url).slice(0, 42)}↗</a>`).join(' · ');
  box.innerHTML = `<div class="why-row"><span class="ai-tag">🌐 why it moved</span>
    <b>${ticker}</b> <span style="color:${chg>=0?'var(--buy)':'var(--sell)'}">${chg>=0?'+':''}${chg}% ${chartPeriod==='1d'?'today':chartPeriod}</span></div>
    <div class="why-text">${d.summary}</div>
    ${src ? `<div class="why-src">${src}</div>` : ''}`;
}

async function refreshChart() {
  renderChips();
  let d;
  try { d = await api(`/api/chart?tickers=${encodeURIComponent(chartTickers.join(','))}&period=${chartPeriod}`); }
  catch { return; }
  // Drop any ticker that didn't resolve (so the chip can warn)
  const resolved = new Set(d.series.filter((s) => s.kind === 'ticker').map((s) => s.label));
  chart.setData(d.series);
  chartTickers = chartTickers.filter((t) => resolved.has(t) || true); // keep; chip shows state
  renderChips(resolved);
}

function renderChips(resolved) {
  const el = $('#chart-chips');
  el.innerHTML = chartTickers.map((t) => {
    const ok = !resolved || resolved.has(t);
    return `<span class="tchip ${ok ? '' : 'bad'}">${t}${ok ? '' : ' (no data)'}<i data-rm="${t}">✕</i></span>`;
  }).join('');
  $$('i[data-rm]', el).forEach((x) => x.addEventListener('click', () => {
    chartTickers = chartTickers.filter((t) => t !== x.dataset.rm); refreshChart();
  }));
}

// ── GSAP scroll choreography ──
function setupScroll() {
  if (!window.gsap || !window.ScrollTrigger) return;
  gsap.registerPlugin(ScrollTrigger);

  // Reveal section headings + cards as they enter
  $$('.reveal').forEach((el) => {
    if (el.closest('.hero')) return;
    gsap.fromTo(el, { opacity: 0, y: 28 },
      { opacity: 1, y: 0, duration: 0.9, ease: 'power3.out',
        scrollTrigger: { trigger: el, start: 'top 88%' } });
  });

  // As you scroll into the body, push the constellation back + dim it,
  // and pull the camera down through the cluster ring.
  gsap.to('#scene', {
    opacity: 0.35, scale: 1.1,
    scrollTrigger: { trigger: '#watchlist', start: 'top bottom', end: 'top top', scrub: true },
  });
}

// ── Watchlist ──
async function loadWatchlist() {
  const grid = $('#wl-grid');
  let rows = [];
  try { rows = await api('/api/watchlist'); } catch { grid.innerHTML = '<p style="color:#5c6680">Watchlist unavailable.</p>'; return; }
  rows.sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  $('#wl-meta').textContent = `${rows.length} tracked`;

  const recColor = { BUY: 'var(--buy)', HOLD: 'var(--hold)', SELL: 'var(--sell)' };
  grid.innerHTML = rows.map((r) => {
    const rec = r.rating || 'na';
    const dCls = (r.delta ?? 0) > 0 ? 'delta-up' : (r.delta ?? 0) < 0 ? 'delta-down' : '';
    const dStr = r.delta == null ? '—' : (r.delta > 0 ? `▲+${r.delta}` : r.delta < 0 ? `▼${r.delta}` : '•0');
    const st = staleness(r.scored_at);
    const relScore = ago(r.scored_at);
    const gCls = (r.rev_growth ?? 0) > 0 ? 'delta-up' : (r.rev_growth ?? 0) < 0 ? 'delta-down' : '';
    return `<div class="card reveal" data-tkr="${r.ticker}" style="--rec:${recColor[rec] || 'var(--ink-faint)'}">
      <div class="freshdot" style="background:${FDOT[st]}" title="${relScore ? 'scored ' + relScore : 'not yet scored'}"></div>
      <div class="ctop">
        <div>
          <div class="tkr">${r.ticker}</div>
          <div class="co">${r.earnings_flag ? r.earnings_flag : (r.score == null ? 'not yet scored' : 'scored ' + (relScore || '—'))}</div>
        </div>
        <div class="scoreblock">
          <div class="score">${r.score ?? '—'}</div>
          <div class="rec-pill rec-${rec}">${rec === 'na' ? 'N/A' : rec}</div>
        </div>
      </div>
      <div class="metrics6">
        <div><span>P/E</span><b>${fmt(r.pe)}</b></div>
        <div><span>Fwd P/E</span><b>${fmt(r.forward_pe)}</b></div>
        <div><span>PEG</span><b>${fmt(r.peg)}</b></div>
        <div><span>Growth</span><b class="${gCls}">${fmt(r.rev_growth, '%')}</b></div>
        <div><span>Op margin</span><b>${fmt(r.op_margin, '%')}</b></div>
        <div><span>Δ score</span><b class="${dCls}">${dStr}</b></div>
      </div>
    </div>`;
  }).join('');

  $$('.card', grid).forEach((c) => c.addEventListener('click', () => openCoverage(c.dataset.tkr)));
}

// ── Sector explorer ──
async function loadSector(path) {
  const grid = $('#sec-grid'), crumbs = $('#crumbs');
  let data;
  try { data = await api('/api/sector?path=' + encodeURIComponent(path.join('/'))); }
  catch { grid.innerHTML = '<p style="color:#5c6680">Sector data unavailable.</p>'; return; }

  // breadcrumbs
  crumbs.innerHTML = data.path.map((seg, i) => {
    const sub = data.path.slice(0, i + 1);
    const label = i === 0 ? '🌌 ' + seg : seg.split(' (')[0];
    return `<a data-path="${sub.join('/')}">${label}</a>` +
      (i < data.path.length - 1 ? '<span class="sep">/</span>' : '');
  }).join('');
  $$('a', crumbs).forEach((a) => a.addEventListener('click', () => loadSector(a.dataset.path.split('/'))));

  const tiltClass = (t) => t == null ? '' : t <= -10 ? 'cheap' : t >= 10 ? 'rich' : '';
  const tiltTxt = (t) => t == null ? '' : t <= -10 ? `cheap ${t.toFixed(0)}% vs universe`
    : t >= 10 ? `rich +${t.toFixed(0)}% vs universe` : `in-line ${t > 0 ? '+' : ''}${t.toFixed(0)}%`;

  if (data.children.length) {
    // sort by buy-potential
    data.children.sort((a, b) => (b.agg.avg_composite ?? -1) - (a.agg.avg_composite ?? -1));
    grid.innerHTML = data.children.map((c) => {
      const a = c.agg || {};
      const tot = (a.buy || 0) + (a.hold || 0) + (a.sell || 0) || 1;
      const av = a.avg_composite != null ? Math.round(a.avg_composite) : '—';
      const rec = a.recommendation || 'na';
      return `<div class="sector-card" data-path="${c.path.join('/')}" ${c.is_leaf ? 'data-leaf="1"' : ''}>
        <div class="nm">${c.name.split(' (')[0]}</div>
        <div class="sub">${c.is_leaf ? 'leaf' : c.path.length + ' deep'} · ${c.n_stocks} stocks · ${a.coverage_pct ?? 0}% scored</div>
        <div class="agg"><span class="av" style="color:${rec==='BUY'?'var(--buy)':rec==='SELL'?'var(--sell)':'var(--hold)'}">${av}</span>
          <span class="rec-pill rec-${rec}">${rec==='na'?'N/A':rec}</span></div>
        <div class="bhsbar">
          <i class="b" style="width:${(a.buy||0)/tot*100}%"></i>
          <i class="h" style="width:${(a.hold||0)/tot*100}%"></i>
          <i class="s" style="width:${(a.sell||0)/tot*100}%"></i>
        </div>
        <div class="tilt ${tiltClass(a.valuation_tilt)}">${tiltTxt(a.valuation_tilt)}</div>
      </div>`;
    }).join('');
    $$('.sector-card', grid).forEach((c) => c.addEventListener('click', () => loadSector(c.dataset.path.split('/'))));
  } else {
    // leaf → list constituents
    grid.innerHTML = data.constituents.map((s) => {
      const rec = s.rating || 'na';
      return `<div class="sector-card" data-tkr="${s.ticker}">
        <div class="nm">${s.ticker} <span style="color:var(--ink-faint);font-weight:400">${(s.name||'').slice(0,22)}</span></div>
        <div class="agg"><span class="av" style="color:${rec==='BUY'?'var(--buy)':rec==='SELL'?'var(--sell)':'var(--hold)'}">${s.score ?? '—'}</span>
          <span class="rec-pill rec-${rec}">${rec==='na'?'N/A':rec}</span></div>
      </div>`;
    }).join('');
    $$('.sector-card', grid).forEach((c) => c.addEventListener('click', () => openCoverage(c.dataset.tkr)));
  }
}

// ── Coverage drawer ──
const drawer = $('#drawer'), dwrap = $('#dwrap');
$('#dclose').addEventListener('click', closeDrawer);
addEventListener('keydown', (e) => e.key === 'Escape' && closeDrawer());

function closeDrawer() {
  drawer.classList.remove('open', 'wide');
  if (constellation) constellation.resetView();
}

// Real phases of a coverage build (fundamentals → score → peers → technicals →
// news → LLM thesis). Cumulative % marks roughly where each lands on a cold ~55s
// rebuild; a warm cache resolves instantly and we just flash to 100%.
const COVERAGE_PHASES = [
  ['Fetching fundamentals',      8,  4],
  ['Scoring valuation & growth', 18, 2],
  ['Building peer comp sheet',   42, 14],
  ['Computing technicals & ATR', 58, 8],
  ['Pulling news & moves',       74, 9],
  ['Writing the analyst thesis', 96, 16],
];

function _loaderShell(ticker, refresh) {
  return `<div class="cov-loader">
    <div class="cl-tkr">${ticker}</div>
    <div class="cl-sub">${refresh ? 'Rebuilding with live data' : 'Building coverage'} · this can take ~30–60s on a cold build</div>
    <div class="cl-bar"><i id="clbar"></i></div>
    <div class="cl-pct"><span id="clpct">0%</span><span id="clphase">starting…</span></div>
    <ul class="cl-steps">
      ${COVERAGE_PHASES.map((p, i) => `<li id="clstep-${i}"><span class="dot"></span>${p[0]}</li>`).join('')}
    </ul>
  </div>`;
}

let _covAnim = null;
function _startCoverageProgress() {
  const bar = $('#clbar'), pctEl = $('#clpct'), phaseEl = $('#clphase');
  if (!bar) return;
  const t0 = performance.now();
  // map elapsed → which phase + a target %, easing toward 96 (never hit 100 until done)
  function frame() {
    const el = performance.now() - t0;
    // find current phase by cumulative time
    let acc = 0, idx = 0, startPct = 0;
    for (let i = 0; i < COVERAGE_PHASES.length; i++) {
      const durMs = COVERAGE_PHASES[i][2] * 1000;
      if (el < acc + durMs) {
        idx = i;
        const within = (el - acc) / durMs;
        const prev = i === 0 ? 0 : COVERAGE_PHASES[i - 1][1];
        startPct = prev + (COVERAGE_PHASES[i][1] - prev) * Math.min(within, 1);
        break;
      }
      acc += durMs; idx = i; startPct = COVERAGE_PHASES[i][1];
    }
    const p = Math.min(startPct, 96);
    bar.style.width = p + '%';
    pctEl.textContent = Math.round(p) + '%';
    phaseEl.textContent = COVERAGE_PHASES[idx][0] + '…';
    COVERAGE_PHASES.forEach((_, i) => {
      const li = $('#clstep-' + i);
      if (!li) return;
      li.classList.toggle('done', i < idx);
      li.classList.toggle('active', i === idx);
    });
    _covAnim = requestAnimationFrame(frame);
  }
  frame();
}
function _finishCoverageProgress() {
  if (_covAnim) cancelAnimationFrame(_covAnim), _covAnim = null;
  const bar = $('#clbar'), pctEl = $('#clpct'), phaseEl = $('#clphase');
  if (bar) { bar.style.width = '100%'; if (pctEl) pctEl.textContent = '100%'; if (phaseEl) phaseEl.textContent = 'complete'; }
  $$('.cl-steps li').forEach((li) => li.classList.add('done'));
}

async function openCoverage(ticker, refresh = false) {
  drawer.classList.add('open');
  drawer.classList.remove('wide');  // coverage uses the standard-width drawer
  dwrap.innerHTML = _loaderShell(ticker, refresh);
  _startCoverageProgress();
  let r;
  try {
    r = await api(`/api/coverage/${ticker}${refresh ? '?refresh=1' : ''}`);
  } catch (e) {
    _finishCoverageProgress();
    dwrap.innerHTML = `<div class="dloading">Could not load ${ticker}: ${e.message}</div>`;
    return;
  }
  _finishCoverageProgress();
  // tiny beat so the 100% reads, then render
  setTimeout(() => renderCoverage(r), 220);
  // A refresh rebuilt live numbers → reflect them in the watchlist immediately
  // (patch the matching card in place; no full reload), and re-tint its star.
  if (refresh) {
    patchWatchlistCard(r);
    if (constellation) constellation.updateStar(r.ticker, r.composite, r.recommendation);
  }
}

// Patch a single watchlist card with fresh coverage numbers, in place.
function patchWatchlistCard(r) {
  const card = document.querySelector(`.card[data-tkr="${r.ticker.toUpperCase()}"]`);
  const f = r.fundamentals || {};
  const recColor = { BUY: 'var(--buy)', HOLD: 'var(--hold)', SELL: 'var(--sell)' };
  const rec = r.recommendation || 'na';
  const gCls = (f.revenue_growth_yoy ?? 0) > 0 ? 'delta-up' : (f.revenue_growth_yoy ?? 0) < 0 ? 'delta-down' : '';
  const inner = `
      <div class="freshdot" style="background:var(--buy)" title="just refreshed"></div>
      <div class="ctop">
        <div>
          <div class="tkr">${r.ticker}</div>
          <div class="co">scored just now</div>
        </div>
        <div class="scoreblock">
          <div class="score">${r.composite ?? '—'}</div>
          <div class="rec-pill rec-${rec}">${rec === 'na' ? 'N/A' : rec}</div>
        </div>
      </div>
      <div class="metrics6">
        <div><span>P/E</span><b>${fmt(f.pe)}</b></div>
        <div><span>Fwd P/E</span><b>${fmt(f.forward_pe)}</b></div>
        <div><span>PEG</span><b>${fmt(f.peg)}</b></div>
        <div><span>Growth</span><b class="${gCls}">${fmt(f.revenue_growth_yoy, '%')}</b></div>
        <div><span>Op margin</span><b>${fmt(f.operating_margin, '%')}</b></div>
        <div><span>Δ score</span><b>•0</b></div>
      </div>`;
  if (card) {
    card.style.setProperty('--rec', recColor[rec] || 'var(--ink-faint)');
    card.innerHTML = inner;
    card.addEventListener('click', () => openCoverage(r.ticker));
    // brief highlight pulse so the user sees it updated
    card.classList.add('just-updated');
    setTimeout(() => card.classList.remove('just-updated'), 1400);
  } else {
    // Not currently on the watchlist (e.g. opened from a sector/star) → it's now
    // tracked+scored, so refetch the list so it appears.
    loadWatchlist();
  }
}

function renderCoverage(r) {
  const rec = r.recommendation || 'HOLD';
  const recColor = rec === 'BUY' ? 'var(--buy)' : rec === 'SELL' ? 'var(--sell)' : 'var(--hold)';
  const rb = r.returns || {};
  const d1 = rb.d1;
  const mvColor = (d1 ?? 0) > 0 ? 'var(--buy)' : (d1 ?? 0) < 0 ? 'var(--sell)' : 'var(--ink-dim)';
  const arrow = (d1 ?? 0) > 0 ? '▲' : (d1 ?? 0) < 0 ? '▼' : '■';
  const f = r.fundamentals || {};
  const v = r.valuation || {};
  const t = r.technicals || {};

  const retChip = (l, x) => x == null ? '' :
    `<span style="color:${x>0?'var(--buy)':x<0?'var(--sell)':'var(--ink-dim)'}">${l} ${x>0?'+':''}${x.toFixed(1)}%</span>`;

  dwrap.innerHTML = `
    <div class="dhead">
      <div class="tkr">${r.ticker}${r.sector ? ' · ' + r.sector : ''}</div>
      <h3>${r.name || r.ticker}</h3>
      <div class="dprice">
        <span class="p">${money(r.price)}</span>
        <span class="mv" style="color:${mvColor}">${d1 != null ? `${arrow} ${Math.abs(d1).toFixed(2)}% today` : ''}</span>
        <span class="ext-chip" id="ext-chip"></span>
      </div>
      <div class="returns">
        ${retChip('1W', rb.w1)} ${retChip('1M', rb.m1)} ${retChip('YTD', rb.ytd)} ${retChip('1Y', rb.y1)}
      </div>
      <div class="dverdict">
        <span class="big" style="color:${recColor}">${rec}</span>
        <span class="dgauge">${r.composite}/100 · ${r.rating_reason || ''}</span>
      </div>
      <div style="margin-top:6px">${freshnessChip(r.as_of, 'Coverage built')}</div>
    </div>

    ${r.thesis ? `<div class="dsection"><h4>Thesis</h4><div class="thesis">${r.thesis}</div></div>` : ''}

    <div class="dsection"><h4>Fundamentals</h4>
      <div class="kv">
        <div class="row"><span>P/E</span><span>${fmt(f.pe)}</span></div>
        <div class="row"><span>Forward P/E</span><span>${fmt(f.forward_pe)}</span></div>
        <div class="row"><span>PEG</span><span>${fmt(f.peg)}</span></div>
        <div class="row"><span>Rev growth</span><span>${fmt(f.revenue_growth_yoy, '%')}</span></div>
        <div class="row"><span>Op margin</span><span>${fmt(f.operating_margin, '%')}</span></div>
        <div class="row"><span>Next earnings</span><span>${f.next_earnings_date || '—'}</span></div>
      </div>
    </div>

    ${v.metrics ? `<div class="dsection"><h4>Valuation vs Peers — ${v.industry || ''}</h4>
      <div class="kv">${v.metrics.map(m =>
        `<div class="row"><span>${m.name}</span><span>${fmt(m.target)} vs ${fmt(m.peer_median)} · ${m.read}</span></div>`).join('')}</div>
      ${v.peers && v.peers.length ? `<div class="peers" style="margin-top:14px">${v.peers.map(p => `<a data-tkr="${p}">${p}</a>`).join('')}</div>` : ''}
    </div>` : ''}

    ${t.summary ? `<div class="dsection"><h4>Technicals</h4>
      <div class="kv">
        <div class="row"><span>Trend</span><span>${t.trend}${t.golden_cross?' · golden cross':t.death_cross?' · death cross':''}</span></div>
        <div class="row"><span>RSI(14)</span><span>${fmt(t.rsi_14)}</span></div>
        <div class="row"><span>50/200 MA</span><span>${fmt(t.ma_50)} / ${fmt(t.ma_200)}</span></div>
        <div class="row"><span>Support/Resist</span><span>${fmt(t.support)} / ${fmt(t.resistance)}</span></div>
      </div></div>` : ''}

    ${r.news && r.news.summary ? `<div class="dsection"><h4>News & Moves</h4>
      <div style="color:var(--ink-dim);font-size:14px;line-height:1.6">${r.news.summary}</div></div>` : ''}

    <div class="dsection" style="border-top:1px solid var(--panel-edge);padding-top:18px">
      ${freshnessChip(r.as_of, 'Last full build')}
    </div>`;

  // peer clicks
  $$('.peers a', dwrap).forEach((a) => a.dataset.tkr && a.addEventListener('click', () => openCoverage(a.dataset.tkr)));
  // every Refresh-now button in the drawer rebuilds this ticker live
  $$('.frefresh', dwrap).forEach((b) => b.addEventListener('click', () => openCoverage(r.ticker, true)));

  // Pre/after-hours chip (live) — populated async so it never blocks render.
  api(`/api/extended/${r.ticker}`).then((e) => {
    const chip = $('#ext-chip');
    if (!chip || !e || !e.label || e.pct == null) return;
    const col = e.pct > 0 ? 'var(--buy)' : e.pct < 0 ? 'var(--sell)' : 'var(--ink-dim)';
    const arr = e.pct > 0 ? '▲' : e.pct < 0 ? '▼' : '■';
    chip.innerHTML = `<span class="extlbl">${e.label}</span> $${e.price} `
      + `<b style="color:${col}">${arr} ${Math.abs(e.pct).toFixed(2)}%</b>`;
  }).catch(() => {});
}

// Nav smooth-scroll + reset 3D when returning to top
$$('nav a[href^="#"]').forEach((a) => a.addEventListener('click', (e) => {
  const id = a.getAttribute('href');
  if (id === '#universe' && constellation) constellation.resetView();
}));

boot();
