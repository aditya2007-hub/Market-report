/* Fills index.html with data from data-daily.json / data-weekly.json.
   You normally only edit index.html and style.css for design changes. */
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v, d = 2) => Number(v).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = v => (v >= 0 ? "+" : "") + Number(v).toFixed(2) + "%";
const cls = v => (v >= 0 ? "up" : "down");
const safeUrl = u => (/^https?:\/\//i.test(u) ? u : "#");
const INVERSE = ["India VIX"]; // rising = bad

let mode = (new URLSearchParams(location.search).get("mode") || "daily").toLowerCase();
if (mode !== "weekly") mode = "daily";

function spark(values, color, w = 200, h = 40, fill = true) {
  if (!values || values.length < 2) return "";
  const min = Math.min(...values), max = Math.max(...values), rng = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 3 - ((v - min) / rng) * (h - 6)]);
  const line = pts.map(p => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
  const area = fill ? `<polygon points="0,${h} ${line} ${w},${h}" fill="${color}" opacity="0.12"/>` : "";
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${area}<polyline points="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}
const colorFor = (v, name) => {
  const good = INVERSE.includes(name) ? v < 0 : v >= 0;
  return getComputedStyle(document.documentElement).getPropertyValue(good ? "--up" : "--down").trim() || (good ? "#0a8f3c" : "#c62828");
};
const clsFor = (v, name) => ((INVERSE.includes(name) ? v < 0 : v >= 0) ? "up" : "down");

function renderCards(d) {
  const names = ["Nifty 50", "Sensex", "Bank Nifty", "India VIX"];
  $("cards").innerHTML = names.map(n => {
    const m = d.indices.find(x => x.name === n);
    if (!m) return "";
    const h = d.history[n];
    return `<div class="stat"><div class="name">${esc(n)}</div><div class="value">${num(m.last)}</div>
      <div class="chg ${clsFor(m.pct, n)}">${pct(m.pct)} <span class="muted">${esc(d.period_label)}</span></div>
      ${h ? spark(h.values.slice(-30), colorFor(m.pct, n), 200, 40) : ""}</div>`;
  }).join("");
}

function renderBreadth(d) {
  const { adv, dec } = d.breadth, tot = adv + dec;
  if (!tot) { $("breadth").innerHTML = '<span class="muted">Data unavailable.</span>'; return; }
  $("breadth").innerHTML = `<div><b class="up">${adv} advancing</b> &nbsp;/&nbsp; <b class="down">${dec} declining</b></div>
    <div class="breadth-bar"><div style="width:${(adv / tot) * 100}%;background:var(--up)"></div><div style="width:${(dec / tot) * 100}%;background:var(--down)"></div></div>`;
}

function renderSummary(d) {
  let out = "", inList = false;
  for (let line of String(d.summary).split("\n")) {
    line = line.trim().replace(/\*\*/g, "");
    if (/^[-*] /.test(line)) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${esc(line.slice(2))}</li>`; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    if (line.startsWith("#")) out += `<h3>${esc(line.replace(/^#+\s*/, ""))}</h3>`;
    else if (line) out += `<p>${esc(line)}</p>`;
  }
  if (inList) out += "</ul>";
  out += `<div class="muted">${d.summary_source === "ai" ? "AI-assisted summary (based only on the data and headlines on this page)" : "Auto-generated summary"}</div>`;
  $("summary").innerHTML = out;
}

function renderCharts(d) {
  const names = ["Nifty 50", "Sensex", "Bank Nifty"].filter(n => d.history[n]);
  $("charts").innerHTML = names.map(n => {
    const v = d.history[n].values, first = v[0], last = v[v.length - 1], ch = ((last - first) / first) * 100;
    return `<div class="chart"><div class="name">${esc(n)} <span class="${cls(ch)}">${pct(ch)}</span> <span class="muted">over period</span></div>
      ${spark(v, colorFor(ch, n), 300, 110)}
      <div class="muted">${esc(d.history[n].dates[0])} to ${esc(d.history[n].dates[v.length - 1])} &middot; low ${num(Math.min(...v), 0)} &middot; high ${num(Math.max(...v), 0)}</div></div>`;
  }).join("") || '<span class="muted">Data unavailable.</span>';
}

function renderSectors(d) {
  $("sector-title").textContent = `Sector performance (${d.period_label})`;
  if (!d.sectors.length) { $("sectors").innerHTML = '<span class="muted">Data unavailable.</span>'; return; }
  const rows = [...d.sectors].sort((a, b) => b.pct - a.pct), mx = Math.max(...rows.map(r => Math.abs(r.pct))) || 1;
  $("sectors").innerHTML = rows.map(r => `<div class="bar-row"><div>${esc(r.name)}</div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(3, (Math.abs(r.pct) / mx) * 100)}%;background:var(${r.pct >= 0 ? "--up" : "--down"})"></div></div>
    <div class="bar-val ${cls(r.pct)}">${pct(r.pct)}</div></div>`).join("");
}

function renderMovers(d) {
  const col = (title, rows, c) => `<div><div class="title ${c}">${title}</div>${rows.map(r =>
    `<div class="mv"><span>${esc(r.name)}</span><b class="${c}">${pct(r.pct)}</b></div>`).join("")}</div>`;
  $("movers").innerHTML = d.top_gainers.length ? `<div class="movers">${col("TOP GAINERS", d.top_gainers, "up")}${col("TOP LOSERS", d.top_losers, "down")}</div>`
    : '<span class="muted">Data unavailable.</span>';
}

function table(rows, d, show52) {
  if (!rows.length) return '<span class="muted">Data unavailable.</span>';
  return `<table><tr><th>Instrument</th><th>Last</th><th>${esc(d.period_label)}</th><th>1M</th>${show52 ? "<th>52W range</th>" : ""}</tr>` +
    rows.map(r => `<tr><td>${esc(r.name)}</td><td>${num(r.last)}</td>
      <td class="${clsFor(r.pct, r.name)}"><b>${pct(r.pct)}</b></td><td class="${clsFor(r.pct1m, r.name)}">${pct(r.pct1m)}</td>
      ${show52 ? `<td>${r.pos != null ? `<span class="range" title="Low ${num(r.lo)} / High ${num(r.hi)}"><i style="width:${r.pos.toFixed(0)}%"></i></span>` : ""}</td>` : ""}</tr>`).join("") + "</table>";
}

function ago(ts) {
  if (!ts) return "";
  const m = Math.round((Date.now() / 1000 - ts) / 60);
  if (m < 60) return Math.max(m, 1) + "m ago";
  if (m < 1440) return Math.round(m / 60) + "h ago";
  return Math.round(m / 1440) + "d ago";
}

function renderNews(d) {
  let out = "";
  for (const [cat, items] of Object.entries(d.news)) {
    if (!items.length) continue;
    out += `<div class="cat">${esc(cat)}</div>` + items.map(i =>
      `<div class="item"><a href="${esc(safeUrl(i.link))}" target="_blank" rel="noopener noreferrer">${esc(i.title)}</a>
       <span class="muted"> - ${esc(i.source)}${i.ts ? " - " + ago(i.ts) : ""}</span></div>`).join("");
  }
  $("news").innerHTML = out || '<span class="muted">No headlines available.</span>';
}

function render(d) {
  $("message").hidden = true;
  $("updated").textContent = "Last updated: " + new Date(d.generated_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) + " IST";
  const b = $("mood"); b.textContent = "MOOD: " + d.mood.label; b.style.background = d.mood.color;
  renderCards(d); renderBreadth(d); renderSummary(d); renderCharts(d); renderSectors(d); renderMovers(d);
  $("indices").innerHTML = table(d.indices, d, true);
  $("global").innerHTML = table(d.global, d, false);
  $("macro").innerHTML = table(d.macro, d, false);
  renderNews(d);
}

async function load() {
  document.querySelectorAll(".toggle button").forEach(btn => btn.classList.toggle("active", btn.dataset.mode === mode));
  try {
    const r = await fetch(`data-${mode}.json?t=${Date.now()}`);
    if (!r.ok) throw new Error(r.status);
    render(await r.json());
  } catch (e) {
    const m = $("message");
    m.hidden = false;
    m.textContent = `No ${mode} report found yet. Run the "Market report" workflow in GitHub Actions (mode: ${mode}) and refresh this page.`;
  }
}

document.querySelectorAll(".toggle button").forEach(btn => btn.addEventListener("click", () => {
  mode = btn.dataset.mode;
  history.replaceState(null, "", "?mode=" + mode);
  load();
}));
load();
