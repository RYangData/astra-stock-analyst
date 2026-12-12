// Lightweight canvas line chart for the Daily Briefing. All series are already
// rebased to % (from the API), so one shared % axis aligns wildly different
// price scales. Indices draw thin/muted; selected tickers draw bright/coloured.
const PALETTE = ['#16f08a', '#5ad7ff', '#f5c451', '#ff7ac6', '#a78bfa', '#fb923c', '#4ade80'];
const INDEX_COLOR = { 'S&P 500': '#8aa0c8', 'Nasdaq': '#b39ddb' };

export class BriefingChart {
  constructor(canvas, legendEl) {
    this.canvas = canvas;
    this.legend = legendEl;
    this.ctx = canvas.getContext('2d');
    this.series = [];
    this._hover = null;
    canvas.addEventListener('pointermove', (e) => {
      const r = canvas.getBoundingClientRect();
      this._hover = { x: e.clientX - r.left, y: e.clientY - r.top };
      this.draw();
    });
    canvas.addEventListener('pointerleave', () => { this._hover = null; this.draw(); });
    window.addEventListener('resize', () => this.draw());
  }

  setData(series) {
    // assign colours: indices fixed muted, tickers from palette
    let pi = 0;
    this.series = series.map((s) => ({
      ...s,
      color: s.kind === 'index' ? (INDEX_COLOR[s.label] || '#8aa0c8') : PALETTE[pi++ % PALETTE.length],
    }));
    this.draw();
    this._renderLegend();
  }

  _bounds() {
    let min = Infinity, max = -Infinity, maxLen = 0;
    for (const s of this.series) {
      for (const p of s.points) { if (p.v < min) min = p.v; if (p.v > max) max = p.v; }
      maxLen = Math.max(maxLen, s.points.length);
    }
    if (!isFinite(min)) { min = -5; max = 5; }
    const pad = (max - min) * 0.12 || 2;
    return { min: min - pad, max: max + pad, maxLen };
  }

  draw() {
    const cvs = this.canvas, ctx = this.ctx;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = cvs.clientWidth, H = cvs.clientHeight || 360;
    cvs.width = W * dpr; cvs.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (!this.series.length) return;

    const padL = 48, padR = 14, padT = 14, padB = 26;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const { min, max, maxLen } = this._bounds();
    const xAt = (i, n) => padL + (n <= 1 ? 0 : (i / (n - 1)) * plotW);
    const yAt = (v) => padT + (1 - (v - min) / (max - min)) * plotH;

    // grid + y labels (% )
    ctx.font = '11px JetBrains Mono, monospace';
    ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    const ticks = 5;
    for (let i = 0; i <= ticks; i++) {
      const v = min + (max - min) * (i / ticks);
      const y = yAt(v);
      ctx.strokeStyle = 'rgba(255,255,255,0.05)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      // zero line accent
      if (Math.abs(v) < (max - min) / ticks / 2) {
        ctx.strokeStyle = 'rgba(255,255,255,0.18)';
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      }
      ctx.fillStyle = '#5c6680';
      ctx.fillText(`${v >= 0 ? '+' : ''}${v.toFixed(0)}%`, padL - 8, y);
    }

    // Shade extended-hours regions (pre/after-market) behind the lines, with a
    // hatch + "EXTENDED HOURS" label so it's unmistakable (esp. when the whole
    // window is pre-market before the 09:30 open).
    const ref = this.series.find((s) => s.points.some((p) => p.ext)) || this.series[0];
    if (ref && ref.points.some((p) => p.ext)) {
      const n = ref.points.length;
      let runStart = null;
      const shade = (a, b) => {
        const x0 = xAt(a, n), x1 = xAt(b, n);
        const w = Math.max(x1 - x0, 1);
        ctx.fillStyle = 'rgba(91,120,255,0.10)';
        ctx.fillRect(x0, padT, w, plotH);
        // diagonal hatch
        ctx.save();
        ctx.beginPath(); ctx.rect(x0, padT, w, plotH); ctx.clip();
        ctx.strokeStyle = 'rgba(120,160,220,0.10)'; ctx.lineWidth = 1;
        for (let xx = x0 - plotH; xx < x1; xx += 9) {
          ctx.beginPath(); ctx.moveTo(xx, padT + plotH); ctx.lineTo(xx + plotH, padT); ctx.stroke();
        }
        ctx.restore();
        // label if the band is wide enough
        if (w > 60) {
          ctx.fillStyle = 'rgba(154,167,189,0.7)';
          ctx.font = '9px JetBrains Mono, monospace';
          ctx.textAlign = 'center'; ctx.textBaseline = 'top';
          ctx.fillText('EXTENDED HOURS', x0 + w / 2, padT + 4);
        }
      };
      ref.points.forEach((p, i) => {
        if (p.ext && runStart === null) runStart = i;
        if (!p.ext && runStart !== null) {
          shade(runStart, i);
          // 09:30 open boundary marker
          ctx.strokeStyle = 'rgba(22,240,138,0.5)'; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
          const ox = xAt(i, n);
          ctx.beginPath(); ctx.moveTo(ox, padT); ctx.lineTo(ox, padT + plotH); ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = 'var(--accent)'; ctx.fillStyle = '#16f08a';
          ctx.font = '9px JetBrains Mono, monospace'; ctx.textAlign = 'left'; ctx.textBaseline = 'top';
          ctx.fillText('▏09:30 open', ox + 3, padT + 4);
          runStart = null;
        }
        if (i === n - 1 && runStart !== null) shade(runStart, i);
      });
    }

    // lines (extended-hours segments drawn dimmer)
    for (const s of this.series) {
      const n = s.points.length;
      const lw = s.kind === 'index' ? 1.2 : 2.2;
      for (let i = 1; i < n; i++) {
        const p0 = s.points[i - 1], p1 = s.points[i];
        ctx.strokeStyle = s.color;
        ctx.lineWidth = lw;
        ctx.globalAlpha = (p1.ext ? 0.4 : (s.kind === 'index' ? 0.7 : 1));
        ctx.beginPath();
        ctx.moveTo(xAt(i - 1, n), yAt(p0.v));
        ctx.lineTo(xAt(i, n), yAt(p1.v));
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      const last = s.points[n - 1];
      ctx.fillStyle = s.color;
      ctx.beginPath(); ctx.arc(xAt(n - 1, n), yAt(last.v), 3, 0, Math.PI * 2); ctx.fill();
    }

    // hover crosshair → nearest index, show each series value
    if (this._hover && this._hover.x > padL && this._hover.x < W - padR) {
      const n = maxLen;
      const frac = (this._hover.x - padL) / plotW;
      const idx = Math.round(frac * (n - 1));
      const x = xAt(idx, n);
      ctx.strokeStyle = 'rgba(255,255,255,0.25)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, H - padB); ctx.stroke();
      // tooltip box
      const rows = this.series.map((s) => {
        const p = s.points[Math.min(idx, s.points.length - 1)];
        return { label: s.label, v: p ? p.v : null, color: s.color, date: p ? p.t : '' };
      });
      const bx = Math.min(x + 12, W - 150), by = padT + 6;
      ctx.fillStyle = 'rgba(10,14,24,0.94)';
      ctx.strokeStyle = 'rgba(120,160,220,0.2)';
      const bh = 18 + rows.length * 16;
      ctx.beginPath(); ctx.roundRect(bx, by, 138, bh, 8); ctx.fill(); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillStyle = '#9aa7bd';
      ctx.fillText(rows[0]?.date || '', bx + 10, by + 12);
      rows.forEach((r, i) => {
        const ry = by + 26 + i * 16;
        ctx.fillStyle = r.color; ctx.fillRect(bx + 10, ry - 4, 8, 8);
        ctx.fillStyle = '#eaf0fb';
        ctx.fillText(`${r.label}`, bx + 24, ry);
        ctx.textAlign = 'right';
        ctx.fillText(r.v == null ? '—' : `${r.v >= 0 ? '+' : ''}${r.v.toFixed(1)}%`, bx + 130, ry);
        ctx.textAlign = 'left';
      });
    }
  }

  _renderLegend() {
    if (!this.legend) return;
    this.legend.innerHTML = this.series.map((s) =>
      `<span class="leg ${s.kind}"><i style="background:${s.color}"></i>${s.label}
        <b style="color:${s.change_pct >= 0 ? 'var(--buy)' : 'var(--sell)'}">${s.change_pct >= 0 ? '+' : ''}${s.change_pct}%</b></span>`
    ).join('');
  }
}
