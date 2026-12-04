// Hidden Cost Checker frontend. Talks only to our own backend (/api/*).
// The CoinGecko API key never reaches the browser.
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const NA = '<span class="mut">n/a</span>';

const state = { mint: null, symbol: null, size: 1000, side: "buy", allPairs: false, presets: [], seq: 0, ready: false };

function usd(v, d = 2) {
  if (v == null || isNaN(v)) return NA;
  const a = Math.abs(v);
  if (a >= 1e9) return "$" + (v / 1e9).toFixed(d) + "B";
  if (a >= 1e6) return "$" + (v / 1e6).toFixed(d) + "M";
  if (a >= 1e4) return "$" + (v / 1e3).toFixed(1) + "K";
  return "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
const pct = (v, d = 3) => (v == null ? NA : (v < 0.001 ? "<0.001" : v >= 10 ? v.toFixed(1) : v.toFixed(d)) + "%");
function tokenPrice(v) {
  if (v == null) return NA;
  if (v >= 1) return "$" + v.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return "$" + Number(v).toPrecision(4).replace(/\.?0+$/, "");
}
const sizeLabel = (v) => "$" + Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });

function showBanner(msg) {
  let b = $("#banner");
  if (!msg) { if (b) b.remove(); return; }
  if (!b) { b = document.createElement("div"); b.id = "banner"; b.dataset.testid = "banner"; document.body.insertBefore(b, $("header").nextSibling); }
  b.textContent = msg;
}
function setLive(cls, text) { const p = $("#live"); p.className = "pill " + cls; p.querySelector("span").textContent = text; }
function setState(s) { $("#results").dataset.state = s; }

async function api(path) {
  const r = await fetch(path);
  let j = null; try { j = await r.json(); } catch (e) { /* ignore */ }
  if (!r.ok) { const e = new Error((j && j.message) || "Request failed (" + r.status + ")"); e.code = j && j.error; throw e; }
  return j;
}

// ------------------------------------------------------------ controls ----
function renderPresets() {
  const box = $("#presets");
  box.innerHTML = '<span class="k">Presets</span>' + state.presets.map((p) =>
    `<button type="button" data-preset="${esc(p.preset)}" data-mint="${esc(p.mint)}">${p.image ? `<img src="${esc(p.image)}" alt="">` : ""}${esc(p.preset)}</button>`).join("");
  box.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    const p = state.presets.find((x) => x.preset === b.dataset.preset);
    pick(p.mint, p.preset); run();
  }));
  markPreset();
}
function markPreset() { document.querySelectorAll("#presets button").forEach((b) => b.classList.toggle("on", b.dataset.mint === state.mint)); }
function pick(mint, symbol) { state.mint = mint; state.symbol = symbol; $("#token-input").value = symbol || mint; markPreset(); }
function parseSize(v) { const n = Number(String(v).replace(/[$,\s]/g, "")); return isFinite(n) ? n : NaN; }
function syncSizeChips() { document.querySelectorAll("#sizes button").forEach((b) => b.classList.toggle("on", Number(b.dataset.size) === state.size)); }
function syncSide() { document.querySelectorAll("#side button").forEach((b) => b.classList.toggle("on", b.dataset.side === state.side)); }

let sugTimer;
$("#token-input").addEventListener("input", (e) => {
  const q = e.target.value.trim(); clearTimeout(sugTimer);
  if (q.length < 2) { $("#suggest").hidden = true; return; }
  sugTimer = setTimeout(async () => {
    try {
      const j = await api("/api/search?q=" + encodeURIComponent(q));
      const box = $("#suggest");
      if (!j.results.length) { box.innerHTML = '<button type="button" disabled>No Solana token found for that search</button>'; box.hidden = false; return; }
      box.innerHTML = j.results.map((r, i) => `<button type="button" data-i="${i}" class="sug">${r.image ? `<img src="${esc(r.image)}" alt="">` : ""}<b>${esc((r.symbol || "").toUpperCase() || "mint")}</b><span>${esc(r.name || "")}</span><small>${r.market_cap_rank ? "#" + r.market_cap_rank : ""}</small></button>`).join("");
      box.hidden = false;
      box.querySelectorAll(".sug").forEach((b) => b.addEventListener("click", () => {
        const r = j.results[b.dataset.i]; pick(r.mint, (r.symbol || "").toUpperCase() || null); box.hidden = true; run();
      }));
    } catch (err) { /* banner handles key problems */ }
  }, 250);
});
$("#token-input").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  const q = e.target.value.trim();
  $("#suggest").hidden = true;
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(q)) { pick(q, null); run(); return; }
  const first = document.querySelector("#suggest .sug"); if (first) first.click();
});
document.addEventListener("click", (e) => { if (!e.target.closest(".suggest-wrap")) $("#suggest").hidden = true; });
document.querySelectorAll("#sizes button").forEach((b) => b.addEventListener("click", () => {
  state.size = Number(b.dataset.size); $("#size-input").value = String(state.size); syncSizeChips(); if (state.mint) run();
}));
$("#size-input").addEventListener("change", () => { const n = parseSize($("#size-input").value); if (!isNaN(n)) { state.size = n; syncSizeChips(); if (state.mint) run(); } });
document.querySelectorAll("#side button").forEach((b) => b.addEventListener("click", () => { state.side = b.dataset.side; syncSide(); if (state.mint) run(); }));
$("#all-pairs").addEventListener("change", (e) => { state.allPairs = e.target.checked; if (state.mint) run(); });
$("#run-btn").addEventListener("click", () => {
  const q = $("#token-input").value.trim();
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(q)) pick(q, null);
  run();
});

// ----------------------------------------------------------------- run ----
async function run() {
  const n = parseSize($("#size-input").value); if (!isNaN(n)) state.size = n; syncSizeChips();
  if (!state.mint) { showError("Pick a preset or search for a token first."); return; }
  const my = ++state.seq;
  setState("loading"); $("#error").hidden = true; $("#empty").hidden = true; $("#run-btn").disabled = true;
  const qs = new URLSearchParams({ mint: state.mint, size: state.size, side: state.side, all_pairs: state.allPairs });
  try {
    const d = await api("/api/check?" + qs);
    if (my !== state.seq) return;
    render(d); setState("ready");
    const u = new URLSearchParams({ token: state.symbol || state.mint, size: state.size, side: state.side });
    history.replaceState(null, "", "?" + u);
  } catch (err) {
    if (my !== state.seq) return;
    if (err.code === "key_not_configured" || err.code === "upstream_auth_failed") showBanner(err.message);
    showError(err.message);
  } finally { if (my === state.seq) $("#run-btn").disabled = false; }
}
function showError(msg) { setState("error"); $("#out").hidden = true; const e = $("#error"); e.textContent = msg; e.hidden = false; }

// -------------------------------------------------------------- render ----
function render(d) {
  const t = d.token, side = d.inputs.side, size = d.inputs.size_usd;
  if (!state.symbol && t.symbol) { state.symbol = t.symbol; }
  $("#out").hidden = false; $("#empty").hidden = true;
  $("#updated").textContent = d.generated_at.slice(11, 19);
  $("#gen").textContent = "snapshot " + d.generated_at.replace("T", " ").replace("Z", " UTC");
  const info = t.info || {};
  const kp = [
    [`${t.image ? `<img src="${esc(t.image)}" alt="">` : ""}${esc(t.symbol || "?")}`, "Token", esc(t.name || "")],
    [tokenPrice(t.price_usd), "Price (onchain)", "CoinGecko onchain token price"],
    [usd(t.total_reserve_usd), "Total reserve, all Solana pools", `${d.pools_found} pools listed · ${d.pools_analysed} analysed`],
    [usd(t.volume_24h_usd), "24h volume, Solana", "all pools"],
    [info.holders != null ? Number(info.holders).toLocaleString("en-US") : NA, "Holders", info.top10_pct != null ? `top 10 hold ${Number(info.top10_pct).toFixed(1)}%` : (info.gt_score != null ? `GT score ${Number(info.gt_score).toFixed(0)}` : "")],
  ];
  $("#kpis").innerHTML = kp.map(([v, l, s], i) => `<div class="kpi"><div class="l">${l}</div><div class="v" ${i === 0 ? 'data-testid="kpi-token"' : ""}>${v}</div><div class="s">${s}</div></div>`).join("");

  // headline
  const c = d.cheapest, verb = side === "buy" ? "buy" : "sell";
  let h;
  if (!c) h = `No pool had a usable reserve for a ${sizeLabel(size)} ${verb} of ${esc(t.symbol)}.`;
  else {
    h = `Cheapest for a <b>${sizeLabel(size)} ${verb}</b> of ${esc(t.symbol)}: <b>${esc(c.dex)} ${esc(c.name)}</b>, est. <b>${usd(c.est_cost_usd)}</b> (${pct(c.est_total_pct)})${c.fee_reported ? "" : ", pool fee not reported"}.`;
    const busy = d.ranked.reduce((m, r) => ((r.volume_24h_usd || 0) > (m.volume_24h_usd || 0) ? r : m), d.ranked[0]);
    if (busy.address === d.ranked[0].address) h += " It is also the busiest pool by 24h volume.";
    else h += ` The busiest pool by 24h volume, ${esc(busy.dex)} ${esc(busy.name)}, is est. <span class="w">${usd(busy.est_cost_usd)}</span>: <span class="w">${usd(busy.est_cost_usd - c.est_cost_usd)}</span> more for the same trade.`;
    if (d.worst && d.worst.est_cost_usd > 2 * c.est_cost_usd) h += ` Across the ${d.ranked.length} ranked pools the estimate runs from ${usd(c.est_cost_usd)} to ${usd(d.worst.est_cost_usd)}.`;
  }
  $("#headline").innerHTML = h;

  const maxCost = Math.max(...d.ranked.map((r) => r.est_cost_usd || 0), 0.0001);
  $("#pool-table tbody").innerHTML = d.ranked.map((r) => row(r, size, maxCost)).join("") || '<tr><td colspan="12" class="mut">No rankable pools.</td></tr>';

  $("#flag-panel").hidden = !d.flagged.length;
  $("#flag-table tbody").innerHTML = d.flagged.map((r) => `<tr class="pool-row" data-pool="${esc(r.address)}">
    <td class="n">${esc(r.dex)}</td><td class="n">${pairCell(r)}</td>
    <td class="r">${r.reserve_usd == null ? "<span class=\"mut\">none reported</span>" : r.reserve_usd < 0.01 ? "<$0.01" : usd(r.reserve_usd)}</td><td class="r">${usd(r.volume_24h_usd)}</td>
    <td class="why">${r.flags.map((f) => esc(f.text)).join("<br>")}</td></tr>`).join("");
}
function pairCell(r) {
  const c = r.counter || {};
  return `<div class="coin">${c.image ? `<img src="${esc(c.image)}" alt="">` : ""}<span>${esc(r.name || "")}</span></div>`;
}
function row(r, size, maxCost) {
  const best = r.rank === 1;
  const fee = r.fee_reported ? `${r.fee_pct}%` : '<span class="fee-nr">not reported</span>';
  const o = r.observed;
  let obs;
  if (!r.observed_checked) obs = '<span class="mut" title="Trades were not fetched">not fetched</span>';
  else if (!o) obs = '<span class="mut" title="Fewer than 10 recent trades">n/a</span>';
  else if (o.gap_bps == null) obs = `<span class="mut" title="Fewer than 20 buy/sell pairs within 30 s of each other">n/a</span><small>${o.trades} trades · ${fmtWin(o.window_seconds)}</small>`;
  else obs = `${o.gap_bps.toFixed(1)} bps<small>${o.gap_pairs} pairs · median trade ${usd(o.median_trade_usd, 0)}</small>`;
  const ge = o ? `${o.trades_at_least_size}<small>of ${o.trades} · biggest ${usd(o.largest_trade_usd, 0)}</small>` : NA;
  const badges = [
    r.concentrated ? '<span class="badge conc" title="Concentrated or non-constant-product liquidity: the estimate is rough.">rough estimate</span>' : "",
    ...r.flags.map((f) => `<span class="badge caut" title="${esc(f.text)}">estimate unreliable</span>`),
    r.size_vs_reserve_pct > 10 ? '<span class="badge red" title="Your size is more than 10% of this pool\'s reported reserve">large vs pool</span>' : "",
  ].join("");
  return `<tr class="pool-row${best ? " best" : ""}" data-rank="${r.rank}" data-pool="${esc(r.address)}">
    <td class="mut">${r.rank}</td>
    <td class="n"><b>${esc(r.dex)}</b>${best ? '<span class="medal">CHEAPEST</span>' : ""}</td>
    <td class="n">${pairCell(r)}</td>
    <td class="r">${fee}</td>
    <td class="r">${usd(r.reserve_usd)}</td>
    <td class="r">${usd(r.volume_24h_usd)}</td>
    <td class="r">${pct(r.est_impact_pct)}</td>
    <td class="r"><b>${usd(r.est_cost_usd)}</b><small>${pct(r.est_total_pct)}${r.fee_reported ? " incl. fee" : " + fee n/r"}</small></td>
    <td><div class="cbar"><div class="b"><i style="width:${Math.max(2, Math.min(100, (r.est_cost_usd / maxCost) * 100)).toFixed(1)}%"></i></div></div></td>
    <td class="r">${obs}</td>
    <td class="r">${ge}</td>
    <td class="n">${badges}</td></tr>`;
}
const fmtWin = (s) => (s >= 3600 ? (s / 3600).toFixed(1) + " h" : s >= 120 ? Math.round(s / 60) + " min" : s + " s");

// ---------------------------------------------------------------- boot ----
setInterval(() => { $("#clock").textContent = new Date().toISOString().slice(11, 19); }, 250);
async function boot() {
  try {
    const h = await api("/api/health");
    if (!h.key_configured) {
      setLive("err", "key not configured");
      showBanner("COINGECKO_API_KEY is not set on the server. Add it in your host's environment variables and redeploy. The app can't fetch data until then.");
      $("#run-btn").disabled = true;
      return;
    }
    setLive("ok", "live · CoinGecko API");
    const p = await api("/api/presets"); state.presets = p.presets; renderPresets();
    state.ready = true;
    const q = new URLSearchParams(location.search);
    if (q.get("size")) { const n = parseSize(q.get("size")); if (!isNaN(n)) { state.size = n; $("#size-input").value = String(n); syncSizeChips(); } }
    if (q.get("side") === "sell") { state.side = "sell"; syncSide(); }
    const tk = q.get("token");
    if (tk) {
      const pre = state.presets.find((x) => x.preset.toLowerCase() === tk.toLowerCase());
      if (pre) pick(pre.mint, pre.preset); else if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(tk)) pick(tk, null);
      if (state.mint) run();
    }
  } catch (err) {
    if (err.code === "key_not_configured") { setLive("err", "key not configured"); showBanner(err.message); }
    else if (err.code === "upstream_auth_failed") { setLive("err", "key rejected"); showBanner(err.message); }
    else { setLive("err", "offline"); showBanner(err.message); }
  }
}
boot();
