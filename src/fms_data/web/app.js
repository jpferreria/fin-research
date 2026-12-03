// FMS Data Dashboard — Interactive OHLCV Canvas, Tabs, Light/Dark Toggle & API Binding

const state = {
  code: null,
  tf: "1d",
  range: "1Y",
  style: "candles",
  showMA: true,
  bars: [],
  visibleBars: [],
  signals: null,
  overlayByDate: new Map(),
  signalByDate: new Map(),
  hoverIdx: -1,
  disclosures: [],
  discTypeFilter: "ALL",
  discSearch: "",
};

const fmtNum = (n, decimals = 2) => {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return Number(n).toLocaleString("en-PH", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
};

const fmtInt = (n) => {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return Math.round(Number(n)).toLocaleString("en-PH");
};

const fmtCompact = (n) => {
  if (n == null || Number.isNaN(Number(n))) return "—";
  const abs = Math.abs(n);
  if (abs >= 1e12) return `${(n / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return fmtNum(n, 2);
};

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

/* ---------- Light / Dark Theme Toggle (Modern Web Guidance) ---------- */
const metaScheme = document.querySelector('meta[name="color-scheme"]');
const darkMQ = window.matchMedia("(prefers-color-scheme: dark)");

function getRenderedScheme() {
  const stored = metaScheme.content;
  if (stored === "light" || stored === "dark") return stored;
  return darkMQ.matches ? "dark" : "light";
}

function applyScheme(value) {
  metaScheme.content = value || "light dark";
  requestAnimationFrame(drawChart);
}

function initThemeToggle() {
  const btn = document.getElementById("theme-toggle");
  btn.addEventListener("click", () => {
    const current = getRenderedScheme();
    const target = current === "dark" ? "light" : "dark";
    const system = darkMQ.matches ? "dark" : "light";
    try {
      if (target === system) {
        localStorage.removeItem("color-scheme");
        applyScheme("light dark");
      } else {
        localStorage.setItem("color-scheme", target);
        applyScheme(target);
      }
    } catch {
      applyScheme(target);
    }
  });

  window.addEventListener("storage", (ev) => {
    if (ev.key === "color-scheme") {
      applyScheme(ev.newValue ?? "light dark");
    }
  });

  darkMQ.addEventListener("change", () => {
    requestAnimationFrame(drawChart);
  });
}

/* ---------- Accessible Tabs ---------- */
function initTabs() {
  const tablist = document.querySelector('[role="tablist"]');
  const tabs = [...tablist.querySelectorAll('[role="tab"]')];
  const panels = tabs.map((t) => document.getElementById(t.id.replace("tab-", "panel-")));

  function selectTab(targetTab, moveFocus = false) {
    tabs.forEach((tab, idx) => {
      const selected = tab === targetTab;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      const panel = panels[idx];
      if (selected) {
        panel.removeAttribute("hidden");
      } else {
        panel.setAttribute("hidden", "until-found");
      }
    });
    targetTab.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (moveFocus) targetTab.focus();
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (e) => {
      let next = null;
      if (e.key === "ArrowRight") next = tabs[(idx + 1) % tabs.length];
      else if (e.key === "ArrowLeft") next = tabs[(idx - 1 + tabs.length) % tabs.length];
      else if (e.key === "Home") next = tabs[0];
      else if (e.key === "End") next = tabs[tabs.length - 1];
      if (next) {
        e.preventDefault();
        selectTab(next, true);
      }
    });
  });

  panels.forEach((panel, idx) => {
    panel.addEventListener("beforematch", () => selectTab(tabs[idx]));
  });
}

/* ---------- Hero, Consensus & Profile Rendering ---------- */
function renderOverview(data) {
  const inst = data.instrument;
  const q = data.latest_quote || {};
  const c = data.consensus || {};

  document.title = `${inst.code} · ₱${fmtNum(q.last_price)} — FMS Data`;
  document.getElementById("hero-code").textContent = inst.code;
  document.getElementById("hero-sector").textContent = inst.sector || "PSE";
  document.getElementById("hero-status").textContent = q.status || "CLOSED";
  document.getElementById("hero-name").textContent = inst.name;
  document.getElementById("hero-price").textContent = fmtNum(q.last_price);

  const changeEl = document.getElementById("hero-change");
  const diff = Number(q.diff ?? 0);
  const pct = Number(q.pct_change ?? 0);
  const sign = diff > 0 ? "+" : "";
  changeEl.textContent = `${sign}${fmtNum(diff)} (${sign}${fmtNum(pct)}%)`;
  changeEl.className = `change-pill ${diff > 0 ? "pos" : diff < 0 ? "neg" : "neutral"}`;

  document.getElementById("hero-captured").textContent = q.trade_date
    ? `Trade date ${q.trade_date} · Captured ${(q.captured_at || "").replace("T", " ").slice(0, 19)}`
    : "No quote snapshot yet";

  const kpis = [
    ["Prev Close", `₱${fmtNum(q.prev_close)}`],
    ["Open", `₱${fmtNum(q.open)}`],
    ["Day High / Low", `${fmtNum(q.high)} / ${fmtNum(q.low)}`],
    ["VWAP", `₱${fmtNum(q.vwap, 4)}`],
    ["Volume", fmtInt(q.volume)],
    ["Turnover", `₱${fmtCompact(q.value)}`],
    ["Trades", fmtInt(q.trades)],
    ["Market Cap", `₱${fmtCompact(inst.market_cap)}`],
  ];

  const kpiGrid = document.getElementById("kpi-grid");
  kpiGrid.innerHTML = kpis
    .map(
      ([label, val]) => `
      <div class="kpi-tile">
        <div class="kpi-label">${label}</div>
        <div class="kpi-value">${val}</div>
      </div>`
    )
    .join("");

  // 52-week range bar
  const lo = Number(q.week52_low ?? 0);
  const hi = Number(q.week52_high ?? 0);
  const last = Number(q.last_price ?? 0);
  const posPct = hi > lo ? Math.max(0, Math.min(100, ((last - lo) / (hi - lo)) * 100)) : 50;
  document.getElementById("range-52w-text").textContent = `₱${fmtNum(lo)} — ₱${fmtNum(hi)}`;
  document.getElementById("range-52w-fill").style.inlineSize = `${posPct}%`;
  document.getElementById("range-52w-marker").style.insetInlineStart = `${posPct}%`;

  // Consensus card
  document.getElementById("consensus-date").textContent = c.as_of_date ? `As of ${c.as_of_date}` : "—";
  document.getElementById("consensus-badge").textContent = c.rating_label || "N/A";
  document.getElementById("consensus-score").textContent = c.rating != null ? fmtNum(c.rating, 1) : "—";
  document.getElementById("consensus-avg").textContent = c.target_avg != null ? `₱${fmtNum(c.target_avg)}` : "—";

  const upside = Number(c.potential_pct ?? 0);
  const upsideEl = document.getElementById("consensus-upside");
  upsideEl.textContent = c.potential_pct != null ? `${upside >= 0 ? "+" : ""}${fmtNum(upside)}%` : "—";
  upsideEl.style.color = upside >= 0 ? "var(--pos)" : "var(--neg)";

  document.getElementById("consensus-low").textContent = c.target_low != null ? `₱${fmtNum(c.target_low)}` : "—";
  document.getElementById("consensus-last").textContent = `₱${fmtNum(c.last_price ?? q.last_price)}`;
  document.getElementById("consensus-high").textContent = c.target_high != null ? `₱${fmtNum(c.target_high)}` : "—";

  const tLo = Number(c.target_low ?? 0);
  const tHi = Number(c.target_high ?? 0);
  if (tHi > tLo) {
    const clamp = (v) => Math.max(2, Math.min(98, ((v - tLo) / (tHi - tLo)) * 100));
    document.getElementById("target-marker-last").style.insetInlineStart = `${clamp(c.last_price ?? last)}%`;
    document.getElementById("target-marker-avg").style.insetInlineStart = `${clamp(c.target_avg ?? last)}%`;
  }

  const ttmItems = [
    ["TTM EPS", `₱${fmtNum(inst.ttm_eps)}`],
    ["TTM P/E", `${fmtNum(inst.ttm_pe)}x`],
    ["P/B Ratio", `${fmtNum(inst.pb_ratio)}x`],
    ["P/S Ratio", `${fmtNum(inst.ps_ratio)}x`],
    ["TTM Div", `₱${fmtNum(inst.ttm_dividend_php)}`],
    ["Div Yield", `${fmtNum(inst.ttm_dividend_yield_pct)}%`],
  ];
  document.getElementById("ttm-mini-grid").innerHTML = ttmItems
    .map(([k, v]) => `<div class="ttm-item"><span class="muted-small">${k}</span><strong class="mono">${v}</strong></div>`)
    .join("");

  // Profile DL
  const profileRows = [
    ["Ticker / Name", `${inst.code} — ${inst.name}`],
    ["Sector", inst.sector || "—"],
    ["Shares Outstanding", fmtInt(inst.shares_outstanding)],
    ["Free Float Shares", fmtInt(inst.free_float_shares)],
    ["Foreign Available", fmtInt(inst.foreign_available)],
    ["Par Value", `₱${fmtNum(inst.par_value)}`],
    ["Latest Earnings", `${inst.earnings_period || "—"} (${inst.report_date || "—"})`],
    ["Incorporation Date", inst.incorporation_date || "—"],
    ["Annual Meeting", inst.annual_meeting || "—"],
    ["Transfer Agent", inst.transfer_agent || "—"],
    ["Website", inst.website || "—"],
    ["Email", inst.email || "—"],
  ];
  document.getElementById("profile-dl").innerHTML = profileRows
    .map(([k, v]) => `<div class="profile-item"><dt>${k}</dt><dd class="mono">${v}</dd></div>`)
    .join("");
}

/* ---------- Interactive OHLCV Canvas Chart ---------- */
function filterBarsByRange(bars, range) {
  if (!bars.length || range === "ALL") return bars;
  const lastDate = new Date(bars[bars.length - 1].bar_ts);
  const cutoff = new Date(lastDate);
  if (range === "3M") cutoff.setMonth(cutoff.getMonth() - 3);
  else if (range === "6M") cutoff.setMonth(cutoff.getMonth() - 6);
  else if (range === "1Y") cutoff.setFullYear(cutoff.getFullYear() - 1);
  else if (range === "3Y") cutoff.setFullYear(cutoff.getFullYear() - 3);
  const cutoffIso = cutoff.toISOString().slice(0, 10);
  const filtered = bars.filter((b) => b.bar_ts >= cutoffIso);
  return filtered.length >= 2 ? filtered : bars;
}

function updateHud(bar, prevBar) {
  const hud = document.getElementById("chart-hud");
  if (!bar) {
    hud.textContent = "Hover or drag across the chart to inspect OHLCV values.";
    return;
  }
  const ref = prevBar ? prevBar.close : bar.open;
  const chg = bar.close - ref;
  const pct = ref ? (chg / ref) * 100 : 0;
  const cls = chg >= 0 ? "val-pos" : "val-neg";
  const sign = chg >= 0 ? "+" : "";
  hud.innerHTML = `
    <span><strong>${bar.bar_ts}</strong></span>
    <span>O: <strong>${fmtNum(bar.open)}</strong></span>
    <span>H: <strong>${fmtNum(bar.high)}</strong></span>
    <span>L: <strong>${fmtNum(bar.low)}</strong></span>
    <span>C: <strong>${fmtNum(bar.close)}</strong></span>
    <span class="${cls}">${sign}${fmtNum(chg)} (${sign}${fmtNum(pct)}%)</span>
    <span>Vol: <strong>${fmtInt(bar.volume)}</strong></span>
  `;
}

function drawChart() {
  const canvas = document.getElementById("ohlcv-canvas");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;

  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(rect.width * dpr);
  canvas.height = Math.round(rect.height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const w = rect.width;
  const h = rect.height;
  const cs = getComputedStyle(document.documentElement);
  const mode = getRenderedScheme() === "dark" ? "dark" : "light";
  const token = (name, fallback) =>
    cs.getPropertyValue(`--${name}-${mode}`).trim() || fallback;

  const cText = token("text-muted", mode === "dark" ? "#94a3b8" : "#475569");
  const cBorder = token("border", mode === "dark" ? "#223047" : "#e2e8f0");
  const cPos = token("pos", mode === "dark" ? "#34d399" : "#059669");
  const cNeg = token("neg", mode === "dark" ? "#fb7185" : "#e11d48");
  const cAccent = token("accent", mode === "dark" ? "#60a5fa" : "#2563eb");

  ctx.clearRect(0, 0, w, h);

  const bars = state.visibleBars;
  if (!bars.length) {
    ctx.fillStyle = cText;
    ctx.font = "13px sans-serif";
    ctx.fillText("No OHLCV data available for this timeframe.", 20, 40);
    return;
  }

  const pad = { top: 16, right: 64, bottom: 28, left: 10 };
  const plotW = w - pad.left - pad.right;
  const plotH = h - pad.top - pad.bottom;
  const priceH = plotH * 0.76;
  const volTop = pad.top + priceH + 10;
  const volH = plotH - priceH - 10;

  let minP = Infinity;
  let maxP = -Infinity;
  let maxV = 0;
  for (const b of bars) {
    if (b.low < minP) minP = b.low;
    if (b.high > maxP) maxP = b.high;
    if (b.volume > maxV) maxV = b.volume;
  }
  const span = Math.max(maxP - minP, 0.01);
  minP -= span * 0.06;
  maxP += span * 0.06;

  const xFor = (i) => pad.left + ((i + 0.5) / bars.length) * plotW;
  const yFor = (p) => pad.top + ((maxP - p) / (maxP - minP)) * priceH;

  // Horizontal grid + Y-axis price labels
  ctx.strokeStyle = cBorder;
  ctx.lineWidth = 1;
  ctx.fillStyle = cText;
  ctx.font = '11px ui-monospace, "SF Mono", monospace';
  ctx.textAlign = "left";
  const gridLines = 5;
  for (let g = 0; g <= gridLines; g++) {
    const val = maxP - (g / gridLines) * (maxP - minP);
    const y = Math.round(pad.top + (g / gridLines) * priceH) + 0.5;
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(w - pad.right, y);
    ctx.stroke();
    ctx.fillText(fmtNum(val, 2), w - pad.right + 8, y + 3.5);
  }

  // Volume histogram
  const step = plotW / bars.length;
  const barW = Math.max(1.5, Math.min(12, step * 0.68));
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const up = b.close >= b.open;
    const vh = maxV ? (b.volume / maxV) * volH : 0;
    ctx.fillStyle = up ? `${cPos}55` : `${cNeg}55`;
    ctx.fillRect(xFor(i) - barW / 2, volTop + volH - vh, barW, vh);
  }

  // Price series
  if (state.style === "area") {
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + priceH);
    grad.addColorStop(0, `${cAccent}40`);
    grad.addColorStop(1, `${cAccent}02`);

    ctx.beginPath();
    bars.forEach((b, i) => {
      const x = xFor(i);
      const y = yFor(b.close);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = cAccent;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.lineTo(xFor(bars.length - 1), pad.top + priceH);
    ctx.lineTo(xFor(0), pad.top + priceH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
  } else {
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const x = xFor(i);
      const up = b.close >= b.open;
      const color = up ? cPos : cNeg;
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1;

      ctx.beginPath();
      ctx.moveTo(x, yFor(b.high));
      ctx.lineTo(x, yFor(b.low));
      ctx.stroke();

      const yO = yFor(b.open);
      const yC = yFor(b.close);
      const top = Math.min(yO, yC);
      const bodyH = Math.max(1.5, Math.abs(yC - yO));
      ctx.fillRect(x - barW / 2, top, barW, bodyH);
    }
  }

  // Optional SMA 20 / 50 / 200 overlays + Buy/Sell crossover markers
  if (state.showMA && state.overlayByDate.size) {
    const drawMA = (key, color) => {
      ctx.beginPath();
      let started = false;
      for (let i = 0; i < bars.length; i++) {
        const ov = state.overlayByDate.get(bars[i].bar_ts);
        const val = ov ? ov[key] : null;
        if (val == null) {
          started = false;
          continue;
        }
        const x = xFor(i);
        const y = yFor(val);
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    };
    drawMA("sma20", mode === "dark" ? "#fbbf24" : "#d97706");
    drawMA("sma50", cAccent);
    drawMA("sma200", mode === "dark" ? "#c084fc" : "#7c3aed");

    for (let i = 0; i < bars.length; i++) {
      const ev = state.signalByDate.get(bars[i].bar_ts);
      if (!ev) continue;
      const x = xFor(i);
      const isBuy = ev.action === "BUY";
      const y = isBuy ? Math.min(pad.top + priceH - 6, yFor(bars[i].low) + 10) : Math.max(pad.top + 8, yFor(bars[i].high) - 10);
      ctx.fillStyle = isBuy ? cPos : cNeg;
      ctx.beginPath();
      if (isBuy) {
        ctx.moveTo(x, y - 6);
        ctx.lineTo(x - 5, y + 3);
        ctx.lineTo(x + 5, y + 3);
      } else {
        ctx.moveTo(x, y + 6);
        ctx.lineTo(x - 5, y - 3);
        ctx.lineTo(x + 5, y - 3);
      }
      ctx.closePath();
      ctx.fill();
    }
  }

  // X-axis date ticks (align outer ticks inward to prevent edge clipping)
  ctx.fillStyle = cText;
  const tickCount = Math.min(6, bars.length);
  for (let t = 0; t < tickCount; t++) {
    const idx = Math.round((t / Math.max(1, tickCount - 1)) * (bars.length - 1));
    ctx.textAlign = t === 0 ? "left" : t === tickCount - 1 ? "right" : "center";
    const tx = t === 0 ? pad.left : t === tickCount - 1 ? w - pad.right : xFor(idx);
    ctx.fillText(bars[idx].bar_ts, tx, h - 8);
  }

  // Interactive crosshair
  if (state.hoverIdx >= 0 && state.hoverIdx < bars.length) {
    const b = bars[state.hoverIdx];
    const cx = xFor(state.hoverIdx);
    const cy = yFor(b.close);

    ctx.save();
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = cText;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(cx, pad.top);
    ctx.lineTo(cx, h - pad.bottom);
    ctx.moveTo(pad.left, cy);
    ctx.lineTo(w - pad.right, cy);
    ctx.stroke();
    ctx.restore();

    ctx.beginPath();
    ctx.arc(cx, cy, 4, 0, Math.PI * 2);
    ctx.fillStyle = cAccent;
    ctx.fill();
  }
}

function initChartInteractions() {
  const canvas = document.getElementById("ohlcv-canvas");
  const handleMove = (clientX) => {
    const bars = state.visibleBars;
    if (!bars.length) return;
    const rect = canvas.getBoundingClientRect();
    const padLeft = 10;
    const padRight = 64;
    const plotW = rect.width - padLeft - padRight;
    const relX = clientX - rect.left - padLeft;
    const idx = Math.max(0, Math.min(bars.length - 1, Math.floor((relX / plotW) * bars.length)));
    if (idx !== state.hoverIdx) {
      state.hoverIdx = idx;
      updateHud(bars[idx], idx > 0 ? bars[idx - 1] : null);
      drawChart();
    }
  };

  canvas.addEventListener("mousemove", (e) => handleMove(e.clientX));
  canvas.addEventListener("touchmove", (e) => {
    if (e.touches[0]) handleMove(e.touches[0].clientX);
  }, { passive: true });
  canvas.addEventListener("mouseleave", () => {
    state.hoverIdx = -1;
    const last = state.visibleBars[state.visibleBars.length - 1];
    const prev = state.visibleBars[state.visibleBars.length - 2];
    updateHud(last, prev);
    drawChart();
  });

  window.addEventListener("resize", () => requestAnimationFrame(drawChart));

  document.querySelectorAll(".seg-btn[data-style]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.style = btn.dataset.style;
      document.querySelectorAll(".seg-btn[data-style]").forEach((b) =>
        b.setAttribute("aria-pressed", String(b === btn))
      );
      drawChart();
    });
  });

  document.querySelectorAll(".seg-btn[data-tf]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.tf = btn.dataset.tf;
      document.querySelectorAll(".seg-btn[data-tf]").forEach((b) =>
        b.setAttribute("aria-pressed", String(b === btn))
      );
      await loadOhlcv();
    });
  });

  document.querySelectorAll(".seg-btn[data-range]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.range = btn.dataset.range;
      document.querySelectorAll(".seg-btn[data-range]").forEach((b) =>
        b.setAttribute("aria-pressed", String(b === btn))
      );
      applyRangeAndDraw();
    });
  });

  const maBtn = document.getElementById("ma-toggle");
  if (maBtn) {
    maBtn.addEventListener("click", () => {
      state.showMA = !state.showMA;
      maBtn.setAttribute("aria-pressed", String(state.showMA));
      drawChart();
    });
  }
}

function applyRangeAndDraw() {
  state.visibleBars = filterBarsByRange(state.bars, state.range);
  state.hoverIdx = -1;
  const meta = document.getElementById("chart-meta");
  if (state.visibleBars.length) {
    const first = state.visibleBars[0].bar_ts;
    const last = state.visibleBars[state.visibleBars.length - 1].bar_ts;
    meta.textContent = `${state.visibleBars.length} bars · ${first} → ${last}`;
    updateHud(
      state.visibleBars[state.visibleBars.length - 1],
      state.visibleBars[state.visibleBars.length - 2]
    );
  }
  drawChart();
}

async function loadOhlcv() {
  const [ohlcvData, sigData] = await Promise.all([
    fetchJSON(`/api/stocks/${state.code}/ohlcv?tf=${state.tf}`),
    fetchJSON(`/api/stocks/${state.code}/signals?tf=${state.tf}`),
  ]);
  state.bars = ohlcvData.bars || [];
  state.signals = sigData;
  state.overlayByDate = new Map((sigData.overlays || []).map((o) => [o.bar_ts, o]));
  state.signalByDate = new Map();
  for (const ev of sigData.recent_signals || []) {
    if (!state.signalByDate.has(ev.date)) state.signalByDate.set(ev.date, ev);
  }
  renderSignals(sigData);
  applyRangeAndDraw();
}

/* ---------- Trend & Buy/Sell Signals ---------- */
function renderSignals(data) {
  const banner = document.getElementById("signals-banner");
  const levelsEl = document.getElementById("signals-levels");
  const factorsEl = document.getElementById("signals-factors-container");
  const eventsEl = document.getElementById("signals-events-list");
  const discEl = document.getElementById("signals-disclaimer");

  if (!data || data.error) {
    banner.innerHTML = `<div class="muted-small">${data?.error || "Not enough OHLCV data for trend signals."}</div>`;
    levelsEl.innerHTML = "";
    factorsEl.innerHTML = "";
    eventsEl.innerHTML = "";
    discEl.textContent = "";
    return;
  }

  const stance = data.stance || "HOLD / WAIT";
  const stanceCls = stance.includes("BUY") ? "stance-buy" : stance.includes("SELL") ? "stance-sell" : "stance-hold";
  const score = Number(data.composite_score || 0);
  const meterPct = Math.max(2, Math.min(98, ((score + 100) / 200) * 100));

  banner.innerHTML = `
    <div>
      <div class="muted-small" style="margin-bottom:0.35rem">Overall Technical Stance (${data.timeframe.toUpperCase()} · as of ${data.as_of_date})</div>
      <span class="stance-badge ${stanceCls}">${stance}</span>
      <span class="muted-small mono" style="margin-left:0.65rem">
        ${data.bullish_count} Bullish · ${data.neutral_count} Neutral · ${data.bearish_count} Bearish
      </span>
    </div>
    <div class="score-meter-wrap">
      <div style="display:flex;justify-content:space-between;font-size:0.78rem">
        <span class="muted-small">Composite Score</span>
        <strong class="mono">${score >= 0 ? "+" : ""}${fmtNum(score, 1)} / 100</strong>
      </div>
      <div class="score-meter-track" aria-hidden="true">
        <div class="score-meter-pin" style="inset-inline-start:${meterPct}%"></div>
      </div>
      <div style="display:flex;justify-content:space-between;font-size:0.7rem" class="muted-small mono">
        <span>-100 Sell</span><span>0 Hold</span><span>+100 Buy</span>
      </div>
    </div>
  `;

  const lv = data.levels || {};
  const ind = data.indicators || {};
  const levelCards = [
    ["20D Support", `₱${fmtNum(lv.support_20d)}`],
    ["20D Resistance", `₱${fmtNum(lv.resistance_20d)}`],
    ["60D Support", `₱${fmtNum(lv.support_60d)}`],
    ["60D Resistance", `₱${fmtNum(lv.resistance_60d)}`],
    ["ATR Stop Ref (1.5×)", `₱${fmtNum(lv.atr_stop_ref)}`],
    ["ATR Target Ref (2×)", `₱${fmtNum(lv.atr_target_ref)}`],
    ["RSI (14)", ind.rsi14 != null ? fmtNum(ind.rsi14, 1) : "—"],
    ["ATR (14)", ind.atr14 != null ? `₱${fmtNum(ind.atr14, 2)}` : "—"],
  ];
  levelsEl.innerHTML = levelCards
    .map(
      ([label, val]) => `
      <div class="kpi-tile">
        <div class="kpi-label">${label}</div>
        <div class="kpi-value">${val}</div>
      </div>`
    )
    .join("");

  const factorRows = (data.factors || [])
    .map((f) => {
      const cls = f.signal === "BULLISH" ? "sig-bullish" : f.signal === "BEARISH" ? "sig-bearish" : "sig-neutral";
      return `
        <tr>
          <th scope="row">${f.name}</th>
          <td><span class="sig-pill ${cls}">${f.signal}</span></td>
          <td>${f.value}</td>
          <td style="text-align:left;font-family:var(--font-sans);white-space:normal">${f.detail}</td>
        </tr>`;
    })
    .join("");

  factorsEl.innerHTML = `
    <div tabindex="0" role="region" aria-label="Indicator scorecard" class="table-wrapper">
      <table class="data-table">
        <caption>Weighted technical &amp; flow indicators</caption>
        <thead>
          <tr>
            <th scope="col">Indicator</th>
            <th scope="col">Signal</th>
            <th scope="col">Reading</th>
            <th scope="col" style="text-align:left">Interpretation</th>
          </tr>
        </thead>
        <tbody>${factorRows}</tbody>
      </table>
    </div>
  `;

  const events = data.recent_signals || [];
  if (!events.length) {
    eventsEl.innerHTML = `<div class="empty-state">No recent MACD or SMA 20/50 crossover events in this window.</div>`;
  } else {
    eventsEl.innerHTML = events
      .map((ev) => {
        const cls = ev.action === "BUY" ? "sig-bullish" : "sig-bearish";
        return `
          <div class="signal-event-row">
            <span class="mono muted-small">${ev.date}</span>
            <span class="sig-pill ${cls}" style="text-align:center">${ev.action}</span>
            <span class="mono"><strong>₱${fmtNum(ev.price)}</strong></span>
            <span><strong>${ev.trigger}</strong> — <span class="muted-small">${ev.detail}</span></span>
          </div>`;
      })
      .join("");
  }

  discEl.textContent = data.disclaimer || "";
}

/* ---------- Financial & Valuation Tables ---------- */
function renderMatrixTable(containerId, caption, groupData, formatMode) {
  const el = document.getElementById(containerId);
  if (!groupData || !groupData.years?.length) {
    el.innerHTML = `<p class="muted-small">No ${caption.toLowerCase()} data ingested yet.</p>`;
    return;
  }

  const years = groupData.years;
  const headCols = years.map((y) => `<th scope="col">${y}</th>`).join("");
  const bodyRows = [];

  for (const sec of groupData.sections) {
    bodyRows.push(`<tr class="section-row"><th colspan="${years.length + 1}" scope="colgroup">${sec.section}</th></tr>`);
    for (const m of sec.metrics) {
      const cells = years
        .map((y) => {
          const val = m.values[String(y)];
          const raw = m.raw[String(y)];
          let display = raw ?? "—";
          if (formatMode === "financials" && val != null) {
            display = fmtCompact(val);
          }
          const negClass = val != null && val < 0 ? ' class="val-neg"' : "";
          return `<td${negClass}>${display}</td>`;
        })
        .join("");
      bodyRows.push(`<tr><th scope="row">${m.metric_name}</th>${cells}</tr>`);
    }
  }

  el.innerHTML = `
    <div tabindex="0" role="region" aria-label="${caption}" class="table-wrapper">
      <table class="data-table">
        <caption>${caption} (${years[years.length - 1]}–${years[0]})</caption>
        <thead>
          <tr><th scope="col">Metric</th>${headCols}</tr>
        </thead>
        <tbody>${bodyRows.join("")}</tbody>
      </table>
    </div>
  `;
}

/* ---------- Dividends ---------- */
function renderDividends(data) {
  const rows = data.dividends || [];
  const barsEl = document.getElementById("dividend-bars");
  const tableEl = document.getElementById("dividends-table-container");
  const badgeEl = document.getElementById("dividend-summary-badge");

  if (!rows.length) {
    barsEl.innerHTML = "";
    tableEl.innerHTML = `<p class="muted-small">No dividend history available.</p>`;
    return;
  }

  const byYear = new Map();
  for (const r of rows) {
    byYear.set(r.year, (byYear.get(r.year) || 0) + Number(r.cash_amount || 0));
  }
  const years = [...byYear.keys()].sort((a, b) => a - b);
  const maxAnnual = Math.max(...byYear.values(), 0.01);
  badgeEl.textContent = `${rows.length} payouts · ${years[0]}–${years[years.length - 1]}`;

  barsEl.innerHTML = years
    .map((yr) => {
      const total = byYear.get(yr);
      const pct = Math.max(8, Math.round((total / maxAnnual) * 100));
      return `
        <div class="div-bar-col">
          <span class="div-bar-val mono">₱${fmtNum(total)}</span>
          <div class="div-bar-rect" style="block-size: ${pct}%" title="${yr}: ₱${fmtNum(total)}"></div>
          <span class="div-bar-yr mono">${yr}</span>
        </div>`;
    })
    .join("");

  const trs = rows
    .map((r) => {
      const isSpecial = r.div_type === "CASH_SPECIAL";
      const pill = `<span class="div-pill ${isSpecial ? "special" : "regular"}">${
        isSpecial ? "Special Cash" : r.div_type
      }</span>`;
      return `
        <tr>
          <th scope="row" class="mono">${r.ex_date}</th>
          <td>${pill}</td>
          <td>${r.cash_amount != null ? `₱${fmtNum(r.cash_amount)}` : "—"}</td>
          <td>${r.record_date || "—"}</td>
          <td>${r.payable_date || "—"}</td>
        </tr>`;
    })
    .join("");

  tableEl.innerHTML = `
    <div tabindex="0" role="region" aria-label="Dividend history table" class="table-wrapper">
      <table class="data-table">
        <caption>Cash &amp; corporate action history</caption>
        <thead>
          <tr>
            <th scope="col">Ex-Date</th>
            <th scope="col">Type</th>
            <th scope="col">Cash / Share</th>
            <th scope="col">Record Date</th>
            <th scope="col">Payable Date</th>
          </tr>
        </thead>
        <tbody>${trs}</tbody>
      </table>
    </div>
  `;
}

/* ---------- Disclosures ---------- */
function renderDisclosures() {
  const listEl = document.getElementById("disclosures-list");
  const q = state.discSearch.trim().toLowerCase();
  const filtered = state.disclosures.filter((d) => {
    if (state.discTypeFilter !== "ALL" && d.disclosure_type !== state.discTypeFilter) return false;
    if (!q) return true;
    return (
      d.headline.toLowerCase().includes(q) ||
      d.disclosure_type.toLowerCase().includes(q)
    );
  });

  if (!filtered.length) {
    listEl.innerHTML = `<p class="muted-small">No disclosures match the current filter.</p>`;
    return;
  }

  listEl.innerHTML = filtered
    .map(
      (d) => `
      <div class="disc-row">
        <span class="mono muted-small">${d.published_at.replace("T", " ").slice(0, 16)}</span>
        <span class="disc-type">${d.disclosure_type}</span>
        <span>${d.headline}</span>
      </div>`
    )
    .join("");
}

function initDisclosures(data) {
  state.disclosures = data.disclosures || [];
  state.discTypeFilter = "ALL";
  const counts = new Map();
  for (const d of state.disclosures) {
    counts.set(d.disclosure_type, (counts.get(d.disclosure_type) || 0) + 1);
  }
  const topTypes = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8);
  const chipsEl = document.getElementById("disclosure-chips");
  chipsEl.innerHTML = [
    `<button type="button" class="chip" data-dtype="ALL" aria-pressed="true">All (${state.disclosures.length})</button>`,
    ...topTypes.map(
      ([t, n]) => `<button type="button" class="chip" data-dtype="${t}" aria-pressed="false">${t} (${n})</button>`
    ),
  ].join("");

  chipsEl.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.discTypeFilter = chip.dataset.dtype;
      chipsEl.querySelectorAll(".chip").forEach((c) =>
        c.setAttribute("aria-pressed", String(c === chip))
      );
      renderDisclosures();
    });
  });

  const searchInput = document.getElementById("disclosure-search");
  searchInput.oninput = () => {
    state.discSearch = searchInput.value;
    renderDisclosures();
  };

  renderDisclosures();
}

/* ---------- DB Status & Audit Runs ---------- */
function renderDbStatus(status) {
  const counts = status.counts || {};
  document.getElementById("db-pill-text").textContent = `SQLite · ${fmtInt(counts.ohlcv_bars)} OHLCV bars`;

  document.getElementById("db-counts-grid").innerHTML = Object.entries(counts)
    .map(
      ([table, cnt]) => `
      <div class="kpi-tile">
        <div class="kpi-label">${table}</div>
        <div class="kpi-value">${fmtInt(cnt)}</div>
      </div>`
    )
    .join("");

  const runs = status.runs || [];
  document.getElementById("runs-table-container").innerHTML = `
    <div tabindex="0" role="region" aria-label="Ingestion audit runs" class="table-wrapper">
      <table class="data-table">
        <caption>Recent ingestion runs</caption>
        <thead>
          <tr>
            <th scope="col">Dataset</th>
            <th scope="col">Code</th>
            <th scope="col">Rows</th>
            <th scope="col">Status</th>
            <th scope="col">Finished (UTC)</th>
          </tr>
        </thead>
        <tbody>
          ${runs
            .map(
              (r) => `
            <tr>
              <th scope="row">${r.dataset}</th>
              <td>${r.code}</td>
              <td>${fmtInt(r.rows_upserted)}</td>
              <td class="${r.status === "success" ? "status-ok" : "status-err"}">${r.status}</td>
              <td>${(r.finished_at || "").replace("T", " ").slice(0, 19)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

/* ---------- Tier 2: Market Depth & Broker Flow ---------- */
function renderMicrostructure(data) {
  const ba = data.broker_activity || {};
  const vp = data.volume_profile || {};
  const ob = data.orderbook || {};

  const asOfParts = [];
  if (ba.trade_date) asOfParts.push(`Broker Flow ${ba.trade_date}${ba.as_of_time ? ` ${ba.as_of_time}` : ""}`);
  if (vp.trade_date) asOfParts.push(`Volume Profile ${vp.trade_date}`);
  if (ob.captured_at) asOfParts.push(`Order Book ${ob.captured_at.slice(0, 16).replace("T", " ")}`);
  document.getElementById("micro-asof").textContent = asOfParts.join(" · ") || "Awaiting Tier 2 capture";

  // 1. Top 10 Buyers & Sellers
  const brokerGrid = document.getElementById("broker-flow-grid");
  const renderSideTable = (title, sideClass, rows) => {
    if (!rows?.length) {
      return `<div class="empty-state">No ${title.toLowerCase()} data ingested yet.</div>`;
    }
    const maxW = Math.max(...rows.map((r) => Number(r.pct_weight || 0)), 1);
    const body = rows
      .map((r) => {
        const wPct = Math.max(4, Math.round((Number(r.pct_weight || 0) / maxW) * 100));
        return `
          <tr>
            <th scope="row" class="mono">${r.rank}. ${r.broker_code}</th>
            <td>${fmtInt(r.volume)}</td>
            <td>₱${fmtCompact(r.value)}</td>
            <td>${fmtNum(r.avg_price, 4)}</td>
            <td>
              <div class="weight-bar-wrap">
                <span>${fmtNum(r.pct_weight, 1)}%</span>
                <div class="weight-track" aria-hidden="true">
                  <div class="${sideClass}" style="inline-size: ${wPct}%"></div>
                </div>
              </div>
            </td>
          </tr>`;
      })
      .join("");
    return `
      <div tabindex="0" role="region" aria-label="${title}" class="table-wrapper">
        <table class="data-table">
          <caption>${title}</caption>
          <thead>
            <tr>
              <th scope="col">Broker</th>
              <th scope="col">Volume</th>
              <th scope="col">Value</th>
              <th scope="col">Avg Price</th>
              <th scope="col">Weight</th>
            </tr>
          </thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;
  };

  brokerGrid.innerHTML =
    renderSideTable("Top 10 Buyers", "weight-fill-buy", ba.buyers) +
    renderSideTable("Top 10 Sellers", "weight-fill-sell", ba.sellers);

  // 2. Volume Profile
  const vpEl = document.getElementById("volume-profile-container");
  const vpMeta = document.getElementById("vp-meta");
  if (!vp.levels?.length) {
    vpMeta.textContent = "Not captured yet";
    vpEl.innerHTML = `<div class="empty-state">Drop <code>volume_review.json</code> into <code>data/raw/${state.code}/&lt;date&gt;/</code> and run <code>fms ingest</code> to populate price-level buy-up / sell-down volume bars.</div>`;
  } else {
    vpMeta.textContent = `VWAP ₱${fmtNum(vp.vwap, 4)} · Avg ${fmtInt(vp.avg_trade_shares)} sh/trade`;
    const maxVol = Math.max(...vp.levels.map((l) => Number(l.vol_traded || 0)), 1);
    const body = vp.levels
      .map((l) => {
        const tot = Math.max(Number(l.vol_traded || 0), 1);
        const buyW = ((Number(l.buy_up || 0) / tot) * 100).toFixed(1);
        const midW = ((Number(l.mid_price || 0) / tot) * 100).toFixed(1);
        const sellW = ((Number(l.sell_down || 0) / tot) * 100).toFixed(1);
        const scaleW = Math.max(8, Math.round((tot / maxVol) * 100));
        return `
          <tr>
            <th scope="row" class="mono">₱${fmtNum(l.price)}</th>
            <td>${fmtInt(l.vol_traded)}</td>
            <td>${fmtNum(l.pct_share, 2)}%</td>
            <td>
              <div class="vp-bar-track" style="inline-size: ${scaleW}px" title="Buy ${fmtInt(l.buy_up)} / Sell ${fmtInt(l.sell_down)}">
                <div class="vp-buy" style="inline-size: ${buyW}%"></div>
                <div class="vp-mid" style="inline-size: ${midW}%"></div>
                <div class="vp-sell" style="inline-size: ${sellW}%"></div>
              </div>
            </td>
            <td>${fmtInt(l.trades)}</td>
          </tr>`;
      })
      .join("");
    vpEl.innerHTML = `
      <div tabindex="0" role="region" aria-label="Volume profile" class="table-wrapper">
        <table class="data-table">
          <caption>Price-level volume distribution (${vp.trade_date})</caption>
          <thead>
            <tr>
              <th scope="col">Price</th>
              <th scope="col">Volume</th>
              <th scope="col">% Share</th>
              <th scope="col">Buy / Sell</th>
              <th scope="col">Trades</th>
            </tr>
          </thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;
  }

  // 3. Order Book
  const obEl = document.getElementById("orderbook-container");
  const obMeta = document.getElementById("ob-meta");
  if (!ob.levels?.length) {
    obMeta.textContent = "Not captured yet";
    obEl.innerHTML = `<div class="empty-state">Drop <code>orderbook.json</code> into <code>data/raw/${state.code}/&lt;date&gt;/</code> and run <code>fms ingest</code> to populate Top 10 bid/ask market depth.</div>`;
  } else {
    const l1 = ob.levels[0];
    const spread = l1?.ask_price != null && l1?.bid_price != null ? l1.ask_price - l1.bid_price : null;
    obMeta.textContent = spread != null ? `Spread ₱${fmtNum(spread, 2)}` : `${ob.levels.length} levels`;
    const body = ob.levels
      .map(
        (l) => `
        <tr>
          <th scope="row" class="mono">#${l.level}</th>
          <td>${fmtInt(l.bid_orders)}</td>
          <td class="val-pos">${fmtInt(l.bid_vol)}</td>
          <td class="val-pos">${fmtNum(l.bid_price)}</td>
          <td class="val-neg">${fmtNum(l.ask_price)}</td>
          <td class="val-neg">${fmtInt(l.ask_vol)}</td>
          <td>${fmtInt(l.ask_orders)}</td>
        </tr>`
      )
      .join("");
    obEl.innerHTML = `
      <div tabindex="0" role="region" aria-label="Order book depth" class="table-wrapper">
        <table class="data-table">
          <caption>Order book depth (${ob.captured_at})</caption>
          <thead>
            <tr>
              <th scope="col">Lvl</th>
              <th scope="col"># Bid</th>
              <th scope="col">Bid Vol</th>
              <th scope="col">Bid</th>
              <th scope="col">Ask</th>
              <th scope="col">Ask Vol</th>
              <th scope="col"># Ask</th>
            </tr>
          </thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;
  }
}

/* ---------- Bootstrap ---------- */
async function loadTicker(code) {
  state.code = code;
  const [overview, financials, dividends, disclosures, microstructure] = await Promise.all([
    fetchJSON(`/api/stocks/${code}/overview`),
    fetchJSON(`/api/stocks/${code}/financials`),
    fetchJSON(`/api/stocks/${code}/dividends`),
    fetchJSON(`/api/stocks/${code}/disclosures`),
    fetchJSON(`/api/stocks/${code}/microstructure`),
  ]);

  renderOverview(overview);
  renderMatrixTable("valuation-table-container", "Annual Valuation", financials.groups?.valuation, "valuation");
  renderMatrixTable("financials-table-container", "Annual Financials", financials.groups?.financials, "financials");
  renderDividends(dividends);
  initDisclosures(disclosures);
  renderMicrostructure(microstructure);
  await loadOhlcv();
}

async function boot() {
  initThemeToggle();
  initTabs();
  initChartInteractions();

  const [instData, statusData] = await Promise.all([
    fetchJSON("/api/instruments"),
    fetchJSON("/api/status"),
  ]);
  renderDbStatus(statusData);

  const select = document.getElementById("ticker-select");
  const instruments = instData.instruments || [];
  select.innerHTML = instruments
    .map((i) => `<option value="${i.code}">${i.code} — ${i.name}</option>`)
    .join("");

  select.addEventListener("change", () => loadTicker(select.value));

  if (instruments.length) {
    await loadTicker(instruments[0].code);
  }
}

boot().catch((err) => {
  console.error("Failed to boot FMS Data UI:", err);
  document.getElementById("hero-name").textContent = `Error loading data: ${err.message}`;
});
