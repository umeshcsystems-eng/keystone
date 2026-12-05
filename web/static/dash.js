// Keystone dashboards: tabs, metric tiles with a reporting period, hand-drawn charts. Shares state with app.js (window.KS).
(() => {
  const KS = window.KS;
  const { esc, ICONS } = KS;
  const dash = document.getElementById("dash");
  const thread = document.getElementById("thread");
  const dock = document.querySelector(".dock");
  const tabs = [...document.querySelectorAll("#tabs a")];
  const VIEWS = ["chat", "operations", "finance", "purchasing", "health"];
  let current = "chat";
  let loadToken = 0;
  let period = "all";
  try { period = localStorage.getItem("keystone.period") || "all"; } catch (e) { /* private mode */ }

  // ---------------------------------------------------------------- formatting
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const pretty = (s) => String(s).replace(/_/g, " ").replace(/\bpct\b/, "%").replace(/^./, (c) => c.toUpperCase());
  const monthLabel = (iso) => {
    const m = /^(\d{4})-(\d{2})/.exec(String(iso));
    return m ? `${MONTHS[+m[2] - 1]} ${m[1].slice(2)}` : String(iso);
  };
  function money(v) {
    const a = Math.abs(v);
    if (a >= 1e6) return `$${(v / 1e6).toFixed(a >= 1e8 ? 0 : 1)}M`;
    if (a >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
    return `$${Math.round(v).toLocaleString()}`;
  }
  function val(v, unit, compact = true) {
    if (v === null || v === undefined) return "—";
    switch (unit) {
      case "usd": return compact ? money(v) : `$${Math.round(v).toLocaleString()}`;
      case "ratio": return `${(v * 100).toFixed(1)}%`;
      case "days": return `${v.toFixed(1)} days`;
      case "hours": return `${Math.round(v).toLocaleString()} h`;
      case "count": return Math.round(v).toLocaleString();
      default: return Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
    }
  }
  function ago(iso) {
    if (!iso) return "never";
    const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
    return `${Math.round(mins / 1440)} days ago`;
  }

  // ---------------------------------------------------------------- tiles
  const lockCard = (t, cls = "") =>
    `<div class="tile locked ${cls}"><div class="tile-head"><h3>${esc(t.title)}</h3></div>` +
    `<div class="locked-body">${ICONS.lock}<p>Not in your role</p><small>${esc(t.reason || "")}</small></div></div>`;

  // What the number is based on (period and date, or "snapshot"), with each definition on hover.
  const source = (t, cls) => {
    const defs = Object.values(t.definitions || {}).join("\n\n");
    return `<p class="${cls}" title="${esc(defs)}">${esc(t.basis || "")}<span class="info" aria-label="Definition">i</span></p>`;
  };

  function kpiCard(t) {
    if (t.locked) return lockCard(t, "kpi");
    return `<div class="tile kpi"><p class="kpi-label">${esc(t.title)}</p>` +
      `<p class="kpi-value" title="${esc(val(t.value, t.unit, false))}">${esc(val(t.value, t.unit))}</p>` +
      (t.note ? `<p class="kpi-note">${esc(t.note)}</p>` : "") + source(t, "kpi-src") + "</div>";
  }

  function barChart(t) {
    const nBy = t.by.length, unit = t.units[t.measures[0]];
    const vals = t.rows.map((r) => r[nBy] || 0);
    const max = unit === "ratio" ? 1 : Math.max(...vals, 0) || 1;
    return '<div class="bars">' + t.rows.map((r) => {
      const v = r[nBy], extra = t.measures.slice(1).map((m, i) => val(r[nBy + 1 + i], t.units[m])).join(" · ");
      const label = r.slice(0, nBy).map((x) => (t.by[0] === "month" ? monthLabel(x) : x)).join(" · ");
      return `<div class="bar-row"><span class="bar-label" title="${esc(label)}">${esc(label)}</span>` +
        `<span class="bar-track"><span class="bar-fill" style="width:${Math.max(0, (v || 0) / max * 100).toFixed(1)}%"></span></span>` +
        `<span class="bar-value">${esc(val(v, unit))}${extra ? `<small>${esc(extra)}</small>` : ""}</span></div>`;
    }).join("") + "</div>";
  }

  function columnChart(t) {
    const nBy = t.by.length, unit = t.units[t.measures[0]];
    const W = 1000, H = 250, L = 64, B = 28, T = 12, n = t.rows.length || 1;
    const vals = t.rows.map((r) => r[nBy] || 0), max = Math.max(...vals, 0) || 1;
    const step = (W - L) / n, bw = Math.max(2, step * 0.72), y = (v) => T + (H - T - B) * (1 - v / max);
    const every = Math.ceil(n / 9);
    let svg = `<svg class="cols" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t.title)}">`;
    for (const f of [0, 0.5, 1]) {
      svg += `<line x1="${L}" x2="${W}" y1="${y(max * f)}" y2="${y(max * f)}" class="grid"/>` +
        `<text x="${L - 8}" y="${y(max * f) + 4}" class="axis" text-anchor="end">${esc(val(max * f, unit))}</text>`;
    }
    t.rows.forEach((r, i) => {
      const v = r[nBy] || 0, x = L + i * step + (step - bw) / 2, label = t.by[0] === "month" ? monthLabel(r[0]) : r[0];
      svg += `<rect x="${x.toFixed(1)}" y="${y(v).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, H - B - y(v)).toFixed(1)}" rx="2" class="col">` +
        `<title>${esc(label)}: ${esc(val(v, unit, false))}</title></rect>`;
      if (i % every === 0) svg += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 6}" class="axis" text-anchor="middle">${esc(label)}</text>`;
    });
    return svg + "</svg>";
  }

  function tableOf(t) {
    const nBy = t.by.length;
    return '<div class="table-wrap"><table><thead><tr>' +
      t.columns.map((c, i) => `<th class="${i >= nBy ? "num" : ""}">${esc(pretty(c))}</th>`).join("") + "</tr></thead><tbody>" +
      t.rows.map((r) => "<tr>" + r.map((v, i) => i < nBy ? `<td>${esc(String(v ?? "—"))}</td>`
        : `<td class="num">${esc(val(v, t.units[t.columns[i]]))}</td>`).join("") + "</tr>").join("") +
      "</tbody></table></div>";
  }

  function chartCard(t, i) {
    if (t.locked) return lockCard(t, t.span === 2 ? "wide" : "");
    const body = !t.rows.length ? '<p class="empty">No rows.</p>'
      : t.kind === "column" ? columnChart(t) : t.kind === "table" ? tableOf(t) : barChart(t);
    return `<div class="tile ${t.span === 2 ? "wide" : ""}"><div class="tile-head"><h3>${esc(t.title)}</h3>` +
      `<button class="ask" type="button" data-ask="${i}">Ask about this</button></div>${body}` +
      source(t, "tile-src") + "</div>";
  }

  function header(title, blurb, note, periods) {
    const p = KS.state.person;
    const picker = periods ? `<label class="period">Reporting period <select id="period">` +
      Object.entries(periods).map(([k, v]) => `<option value="${esc(k)}"${k === period ? " selected" : ""}>${esc(v)}</option>`).join("") +
      "</select></label>" : "";
    return `<header class="dash-head"><div><h1>${esc(title)}</h1><p>${esc(blurb)}</p></div>` +
      `<div class="dash-side"><div class="dash-tools"><span class="synth">Synthetic data</span>${picker}</div>` +
      `<p class="dash-who">${note || `Viewing as <strong>${esc(p.name)}</strong> · each tile is a catalog metric, run with this role's permissions and logged`}</p></div></header>`;
  }

  function renderDash(d) {
    const kpis = d.tiles.filter((t) => t.kind === "kpi"), charts = d.tiles.filter((t) => t.kind !== "kpi");
    dash.innerHTML = header(d.title, d.blurb, null, d.periods) +
      `<div class="kpis">${kpis.map(kpiCard).join("")}</div>` +
      `<div class="tiles">${charts.map(chartCard).join("")}</div>`;
    dash.querySelector("#period").addEventListener("change", (e) => {
      period = e.target.value;
      try { localStorage.setItem("keystone.period", period); } catch (err) { /* private mode */ }
      load(current);
    });
    for (const b of dash.querySelectorAll("button.ask")) {
      b.addEventListener("click", () => {
        location.hash = "#/chat";
        setTimeout(() => KS.ask(charts[+b.dataset.ask].ask), 50);
      });
    }
  }

  function renderHealth(h) {
    const status = (s) => `<span class="pill ${s}">${esc(s)}</span>`;
    const checksOk = h.checks.fail === 0 && h.checks.warn === 0;
    const loads = { by: ["source"], measures: ["rows"], units: { rows: "count" }, rows: h.loads.map((r) => [r[0], r[1]]) };
    dash.innerHTML = header(h.title, h.blurb, "The pipeline's own run log, health checks and data tests. No business figures, so every role sees it.") +
      '<div class="kpis">' +
      `<div class="tile kpi"><p class="kpi-label">Health checks</p><p class="kpi-value ${checksOk ? "good" : "bad"}">${h.checks.ok} / ${h.checks.ok + h.checks.warn + h.checks.fail}</p><p class="kpi-src">${h.checks.warn} warn · ${h.checks.fail} fail</p></div>` +
      `<div class="tile kpi"><p class="kpi-label">Data tests passing</p><p class="kpi-value ${h.tests.pass === h.tests.total ? "good" : "bad"}">${h.tests.pass} / ${h.tests.total}</p><p class="kpi-src">monitors tracked separately</p></div>` +
      `<div class="tile kpi"><p class="kpi-label">Quarantined timesheet rows</p><p class="kpi-value">${h.quarantined.toLocaleString()}</p><p class="kpi-src">kept with a reason, never deleted</p></div>` +
      `<div class="tile kpi"><p class="kpi-label">Last successful load</p><p class="kpi-value">${esc(ago(h.last_load))}</p><p class="kpi-src">${h.failed_runs_24h} failed runs in 24 h</p></div>` +
      '</div><div class="tiles">' +
      `<div class="tile wide"><div class="tile-head"><h3>Health checks after the latest load</h3></div><div class="table-wrap"><table><thead><tr><th>Check</th><th>Subject</th><th>Status</th><th>Detail</th></tr></thead><tbody>` +
      h.checks.rows.map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1] || "")}</td><td>${status(r[2])}</td><td class="wrap">${esc(r[3] || "")}</td></tr>`).join("") +
      "</tbody></table></div></div>" +
      `<div class="tile"><div class="tile-head"><h3>Data tests and monitors</h3></div><div class="table-wrap"><table><thead><tr><th>Test</th><th>Type</th><th>Status</th><th class="num">Failing rows</th></tr></thead><tbody>` +
      h.tests.rows.slice(0, 14).map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td>${status(r[2])}</td><td class="num">${r[3].toLocaleString()}</td></tr>`).join("") +
      "</tbody></table></div></div>" +
      `<div class="tile"><div class="tile-head"><h3>Rows loaded per source, all runs</h3></div>${barChart(loads)}</div>` +
      "</div>";
  }

  // ---------------------------------------------------------------- routing
  async function load(name) {
    const token = ++loadToken;
    dash.innerHTML = '<div class="dash-loading"><div class="working"><i></i><i></i><i></i></div></div>';
    try {
      const url = name === "health" ? "/api/health"
        : `/api/dashboard/${name}?user=${encodeURIComponent(KS.state.person.id)}&period=${encodeURIComponent(period)}`;
      const res = await fetch(url);
      const data = await res.json();
      if (token !== loadToken) return;
      if (!res.ok) throw new Error(data.error || res.statusText);
      if (name === "health") renderHealth(data); else renderDash(data);
    } catch (e) {
      if (token === loadToken) dash.innerHTML = `<div class="error">${esc(e.message || "Couldn't load this dashboard.")}</div>`;
    }
  }

  function route() {
    const v = (location.hash.match(/^#\/(\w+)/) || [])[1];
    current = VIEWS.includes(v) ? v : "chat";
    for (const a of tabs) a.classList.toggle("on", a.dataset.view === current);
    const chat = current === "chat";
    thread.hidden = !chat;
    dock.hidden = !chat;
    dash.hidden = chat;
    if (!chat && KS.state.person) load(current);
  }

  KS.personChanged = () => { if (current !== "chat") load(current); };
  window.addEventListener("hashchange", route);
  const waitForPerson = setInterval(() => {      // the person list loads asynchronously in app.js
    if (KS.state.person) { clearInterval(waitForPerson); route(); }
  }, 50);
})();
