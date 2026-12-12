// Okta Docs Agents dashboard — vanilla JS, hand-built SVG charts.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const AGENTS = ["triage", "review", "hygiene"];
const SERIES = { triage: "var(--series-1)", review: "var(--series-2)", hygiene: "var(--series-3)" };

const state = { items: [], kind: "all", q: "", agent: "", days: 30, status: null };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
  return body;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), 4000);
}
function ago(ts) {
  const s = (Date.now() - (typeof ts === "number" ? ts * 1000 : Date.parse(ts))) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}
const money = (v) => (v ? `$${v < 0.01 ? v.toFixed(4) : v.toFixed(2)}` : "—");
const pct = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const ms = (v) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${v}ms`);

// ---------- status ----------
async function loadStatus() {
  const s = (state.status = await api("/api/status"));
  $("#repo-line").innerHTML = `<a href="https://github.com/${esc(s.repo)}" target="_blank" rel="noopener">${esc(s.repo)}</a> · ${esc(s.model)}`;
  const rl = s.rate_limit?.remaining != null ? `GitHub ${s.rate_limit.remaining}/${s.rate_limit.limit}` : "GitHub ?";
  $("#status-pills").innerHTML = [
    `<span class="pill ${s.llm ? "on" : "off"}" title="${s.llm ? "Claude is configured" : "No ANTHROPIC_API_KEY: agents use rule-based mode"}">${s.llm ? "Claude on" : "Rules only"}</span>`,
    `<span class="pill ${s.github_token ? "on" : "off"}" title="API requests left this hour">${rl}</span>`,
    `<span class="pill ${s.github_write ? "on" : "off"}" title="Whether agents can post comments/labels">${s.github_write ? "Write-back on" : "Read-only"}</span>`,
  ].join("");
  const b = s.batch;
  $("#batch-status").textContent = b.running ? `Batch triage ${b.done}/${b.total}…` : "";
  return s;
}

// ---------- inbox ----------
async function loadItems() {
  try {
    state.items = await api("/api/items");
    renderItems();
  } catch (e) {
    $("#items-body").innerHTML = `<tr><td colspan="7" class="muted">${esc(e.message)}</td></tr>`;
  }
}
function renderItems() {
  const q = state.q.toLowerCase();
  const rows = state.items.filter((i) =>
    (state.kind === "all" || i.kind === state.kind) &&
    (!q || `${i.number} ${i.title} ${i.user}`.toLowerCase().includes(q)));
  $("#items-body").innerHTML = rows.length ? rows.map((i) => `
    <tr>
      <td class="num">${i.number}</td>
      <td class="title"><span class="kind">${i.kind === "pr" ? (i.draft ? "Draft PR" : "PR") : "Issue"}</span>
        <a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title)}</a>
        ${i.labels.map((l) => `<span class="lbl">${esc(l)}</span>`).join("")}</td>
      <td class="hide-sm">${esc(i.user)}</td>
      <td class="hide-sm muted">${ago(i.updated_at)}</td>
      <td>${i.triage ? `<span class="badge b-${i.triage.priority}" data-run="${i.triage.run_id}">${i.triage.priority} · ${esc(i.triage.category)}</span>` : '<span class="muted">—</span>'}</td>
      <td>${i.review ? `<span class="badge b-${i.review.verdict}" data-run="${i.review.run_id}">${i.review.score}/100</span>` : '<span class="muted">—</span>'}</td>
      <td class="actions">
        <button class="btn sm" data-act="triage" data-n="${i.number}">Triage</button>
        ${i.kind === "pr" ? `<button class="btn sm" data-act="review" data-n="${i.number}">Review</button>` : ""}
      </td>
    </tr>`).join("") : `<tr><td colspan="7" class="muted">No matching items.</td></tr>`;
}
async function runAgent(agent, n, btn) {
  btn.disabled = true; const label = btn.textContent; btn.textContent = "Running…";
  try {
    const run = await api(`/api/run/${agent}/${n}`, { method: "POST", body: "{}" });
    if (run.status === "error") toast(`${agent} #${n} failed: ${run.error}`);
    openRun(run);
    loadItems(); loadStatus();
  } catch (e) { toast(e.message); }
  finally { btn.disabled = false; btn.textContent = label; }
}

// ---------- runs ----------
async function loadRuns() {
  const runs = await api(`/api/runs?limit=200${state.agent ? `&agent=${state.agent}` : ""}`);
  $("#runs-body").innerHTML = runs.length ? runs.map((r) => `
    <tr data-run="${r.id}" style="cursor:pointer">
      <td class="num">${r.id}</td>
      <td>${r.agent}</td>
      <td>${r.number ? `#${r.number} ` : ""}<span class="muted">${esc((r.title || "").slice(0, 70))}</span></td>
      <td>${resultBadge(r)}</td>
      <td class="muted">${r.mode || "—"}</td>
      <td class="num">${ms(r.duration_ms)}</td>
      <td class="num">${money(r.cost)}</td>
      <td>${r.verdict ? `<span class="badge b-${r.verdict}">${r.verdict}</span>` : '<span class="muted">—</span>'}</td>
      <td class="muted">${ago(r.started_at)}</td>
    </tr>`).join("") : `<tr><td colspan="9" class="muted">No runs yet. Start from the Inbox.</td></tr>`;
}
function resultBadge(r) {
  if (r.status === "error") return `<span class="badge b-error">error</span>`;
  const x = r.result || {};
  if (r.agent === "triage") return `<span class="badge b-${x.priority}">${x.priority} · ${esc(x.category)}</span>`;
  if (r.agent === "review") return `<span class="badge b-${x.verdict}">${esc(x.verdict)} · ${x.score}</span>`;
  if (r.agent === "hygiene") return `<span class="badge b-comment">${x.flagged?.length ?? 0} flagged</span>`;
  return "";
}

// ---------- run drawer ----------
async function openRun(runOrId) {
  const r = typeof runOrId === "object" ? runOrId : await api(`/api/runs/${runOrId}`);
  const x = r.result || {};
  $("#drawer-title").innerHTML = `<b>${r.agent[0].toUpperCase() + r.agent.slice(1)} run #${r.id}</b>
    ${r.number ? ` · <a href="https://github.com/${esc(state.status?.repo)}/issues/${r.number}" target="_blank" rel="noopener">#${r.number}</a>` : ""}
    <div class="muted" style="font-size:12px">${esc(r.title || "")}</div>`;
  const facts = [["Status", r.status], ["Mode", r.mode || "—"], ["Model", r.model || "—"], ["Latency", ms(r.duration_ms)],
    ["Tokens", ((r.input_tokens || 0) + (r.output_tokens || 0)).toLocaleString()], ["Cost", money(r.cost)]];
  let body = `<div class="facts">${facts.map(([k, v]) => `<div class="fact"><div class="k">${k}</div>${esc(v)}</div>`).join("")}</div>`;

  if (r.status === "error") body += `<div class="section"><h3>Error</h3><pre class="comment">${esc(r.error)}\n\n${esc(x.trace || "")}</pre></div>`;
  else if (r.agent === "triage") body += triageView(x);
  else if (r.agent === "review") body += reviewView(x);
  else if (r.agent === "hygiene") body += hygieneView(x);

  if (r.status === "ok" && r.agent !== "hygiene") {
    const can = state.status?.github_write;
    body += `<div class="section"><h3>Comment the agent would post</h3><pre class="comment">${esc(x.github_comment)}</pre>
      <button class="btn" id="btn-post" ${can && !r.posted ? "" : "disabled"} title="${can ? "" : "Read-only mode: set GITHUB_WRITE=true and a GITHUB_TOKEN with write access"}">
        ${r.posted ? "Posted to GitHub ✓" : "Post to GitHub"}</button>
      <button class="btn" id="btn-copy">Copy</button></div>`;
  }
  if (r.status === "ok") {
    const last = r.feedback?.[0];
    body += `<div class="section"><h3>Was this useful?</h3>
      ${last ? `<p class="muted">Last verdict: <span class="badge b-${last.verdict}">${last.verdict}</span> ${esc(last.note || "")}</p>` : ""}
      <div class="feedback"><input id="fb-note" placeholder="Optional note (what was wrong or right?)">
      <button class="btn" data-fb="accept">👍 Accept</button><button class="btn" data-fb="reject">👎 Reject</button></div></div>`;
  }
  $("#drawer-body").innerHTML = body;
  $("#btn-copy")?.addEventListener("click", () => navigator.clipboard.writeText(x.github_comment).then(() => toast("Copied")));
  $("#btn-post")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { openRun(await api(`/api/runs/${r.id}/post`, { method: "POST" })); toast("Posted to GitHub"); }
    catch (err) { toast(err.message); e.target.disabled = false; }
  });
  $$("[data-fb]", $("#drawer-body")).forEach((b) => b.addEventListener("click", async () => {
    const updated = await api(`/api/runs/${r.id}/feedback`, { method: "POST", body: JSON.stringify({ verdict: b.dataset.fb, note: $("#fb-note").value }) });
    toast("Feedback saved"); openRun(updated);
  }));
  const d = $("#drawer"); if (!d.open) d.showModal();
}
function triageView(x) {
  return `<div class="section"><h3>Classification</h3><div class="facts">
      <div class="fact"><div class="k">Priority</div><span class="badge b-${x.priority}">${x.priority}</span></div>
      <div class="fact"><div class="k">Category</div>${esc(x.category)}</div>
      <div class="fact"><div class="k">Area</div>${esc(x.area)}</div>
      <div class="fact"><div class="k">Confidence</div>${pct(x.confidence)}</div></div></div>
    <div class="section"><h3>Summary</h3><p>${esc(x.summary)}</p><p class="muted">${esc(x.rationale)}</p></div>
    <div class="section"><h3>Suggested labels</h3>${x.suggested_labels?.length ? x.suggested_labels.map((l) => `<span class="lbl">${esc(l)}</span>`).join(" ") : '<span class="muted">None</span>'}</div>
    ${x.needs_info?.length ? `<div class="section"><h3>Needs info</h3><ul class="plain">${x.needs_info.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></div>` : ""}
    <div class="section"><h3>Related items</h3>${x.candidates?.length ? `<ul class="plain">${x.candidates.map((c) =>
      `<li>${x.duplicate_of?.includes(c.number) ? "<b>Likely duplicate:</b> " : ""}<a href="${esc(c.url)}" target="_blank" rel="noopener">#${c.number}</a> ${esc(c.title)} <span class="muted">(${c.state})</span></li>`).join("")}</ul>` : '<span class="muted">None found</span>'}</div>`;
}
function reviewView(x) {
  const c = x.severity_counts || {};
  return `<div class="section"><h3>Verdict</h3><div class="facts">
      <div class="fact"><div class="k">Verdict</div><span class="badge b-${x.verdict}">${esc(x.verdict)}</span></div>
      <div class="fact"><div class="k">Quality score</div>${x.score}/100</div>
      <div class="fact"><div class="k">Findings</div>${c.blocker || 0} blocker · ${c.major || 0} major · ${c.minor || 0} minor · ${c.nit || 0} nit</div>
      <div class="fact"><div class="k">Files</div>${x.files_reviewed?.length}/${x.files_total} reviewed</div></div>
      <p>${esc(x.summary)}</p>
      ${x.strengths?.length ? `<ul class="plain">${x.strengths.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}</div>
    <div class="section"><h3>Findings</h3>${x.findings?.length ? x.findings.map((f) => `
      <div class="finding"><span class="src">${f.source === "llm" ? "Claude" : "rule"}</span>
        <span class="badge b-${f.severity}">${f.severity}</span> <b>${esc(f.rule)}</b>
        <div class="loc">${esc(f.file.replace("packages/@okta/vuepress-site/", ""))}:${f.line}</div>
        <div>${esc(f.message)}</div><div class="muted">Suggestion: ${esc(f.suggestion)}</div></div>`).join("") : '<p class="muted">No findings.</p>'}</div>`;
}
function hygieneView(x) {
  return `<div class="section"><h3>Overview</h3><div class="facts">
      <div class="fact"><div class="k">Open items</div>${x.open_total}</div>
      <div class="fact"><div class="k">Open PRs</div>${x.open_prs}</div>
      <div class="fact"><div class="k">Open issues</div>${x.open_issues}</div>
      <div class="fact"><div class="k">Flagged</div>${x.flagged.length}</div></div></div>
    <div class="section"><h3>Flagged items</h3>${x.flagged.length ? `<table class="items"><thead><tr><th>#</th><th>Title</th><th>Idle</th><th>Why</th></tr></thead><tbody>
      ${x.flagged.map((f) => `<tr><td class="num">${f.number}</td><td><a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.title)}</a> <span class="muted">@${esc(f.user)}</span></td>
        <td class="num">${Math.round(f.idle_days)}d</td><td>${f.reasons.map(esc).join("; ")}</td></tr>`).join("")}</tbody></table>` : '<p class="muted">Nothing flagged.</p>'}</div>`;
}

// ---------- charts ----------
const tip = $("#tooltip");
function showTip(e, html) {
  tip.innerHTML = html; tip.hidden = false;
  const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + pad, y = e.clientY + pad;
  if (x + w > innerWidth - 8) x = e.clientX - w - pad;
  if (y + h > innerHeight - 8) y = e.clientY - h - pad;
  tip.style.left = `${x}px`; tip.style.top = `${y}px`;
}
const hideTip = () => (tip.hidden = true);
function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v)), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
function bindTips(el) {
  $$("[data-tip]", el).forEach((m) => {
    m.addEventListener("mousemove", (e) => showTip(e, m.dataset.tip));
    m.addEventListener("mouseleave", hideTip);
  });
}
// Rounded-top bar path anchored to the baseline.
function barPath(x, y, w, h, r = 4) {
  if (h <= 0) return "";
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function stackedBars(el, rows, keys, colors, fmt = null) {
  const total = rows.reduce((s, r) => s + keys.reduce((a, k) => a + r[k], 0), 0);
  if (!total) { el.innerHTML = `<div class="empty">No runs in this range yet.</div>`; return; }
  const W = Math.max(el.clientWidth, 320), H = 220, m = { t: 8, r: 8, b: 26, l: 40 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const rawMax = Math.max(...rows.map((r) => keys.reduce((a, k) => a + r[k], 0)));
  // Counts get whole-number ticks; continuous values (fmt given) get a "nice" max.
  const max = fmt ? niceMax(rawMax) : Math.max(4, Math.ceil(rawMax / 4) * 4);
  fmt = fmt || ((v) => Math.round(v));
  const bw = iw / rows.length, gap = Math.min(4, bw * 0.25);
  let svg = `<svg width="${W}" height="${H}" role="img" aria-label="Runs per day by agent">`;
  for (let i = 0; i <= 4; i++) {
    const y = m.t + ih - (ih * i) / 4;
    svg += `<line class="gridline" x1="${m.l}" x2="${W - m.r}" y1="${y}" y2="${y}"/><text x="${m.l - 6}" y="${y + 4}" text-anchor="end">${fmt((max * i) / 4)}</text>`;
  }
  const every = Math.ceil(rows.length / 8);
  rows.forEach((r, i) => {
    const x = m.l + i * bw + gap / 2, w = bw - gap;
    let y = m.t + ih;
    const tipHtml = `${r.date}<br>` + keys.map((k) => `<i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${colors[k]}"></i> ${k}: <b>${r[k]}</b>`).join("<br>");
    svg += `<g data-tip="${esc(tipHtml)}"><rect class="hit" x="${m.l + i * bw}" y="${m.t}" width="${bw}" height="${ih}"/>`;
    const segs = keys.filter((k) => r[k] > 0);
    segs.forEach((k, j) => {
      const h = (r[k] / max) * ih;
      y -= h;
      const top = j === segs.length - 1;
      const hh = Math.max(0, h - (j > 0 ? 2 : 0)); // 2px surface gap between stacked segments
      svg += top ? `<path class="mark" d="${barPath(x, y, w, hh, 3)}" fill="${colors[k]}"/>`
                 : `<rect class="mark" x="${x}" y="${y}" width="${w}" height="${hh}" fill="${colors[k]}"/>`;
    });
    svg += `</g>`;
    if (i % every === 0) svg += `<text x="${x + w / 2}" y="${H - 8}" text-anchor="middle">${r.date.slice(5)}</text>`;
  });
  svg += `<line class="axis" x1="${m.l}" x2="${W - m.r}" y1="${m.t + ih}" y2="${m.t + ih}"/></svg>`;
  const legend = `<div class="legend">${keys.map((k) => `<span><i style="background:${colors[k]}"></i>${k}</span>`).join("")}</div>`;
  el.innerHTML = legend + svg;
  bindTips(el);
}

function hBars(el, pairs, color = "var(--series-1)", fmt = (v) => v) {
  pairs = pairs.filter(([, v]) => v > 0);
  if (!pairs.length) { el.innerHTML = `<div class="empty">No data yet.</div>`; return; }
  const W = Math.max(el.clientWidth, 280), rowH = 26, m = { l: 118, r: 40 };
  const H = pairs.length * rowH + 4, iw = W - m.l - m.r, max = Math.max(...pairs.map(([, v]) => v));
  let svg = `<svg width="${W}" height="${H}" role="img">`;
  pairs.forEach(([k, v], i) => {
    const y = i * rowH + 4, w = Math.max(2, (v / max) * iw), bh = rowH - 10;
    svg += `<g data-tip="${esc(`${k}: <b>${fmt(v)}</b>`)}"><rect class="hit" x="0" y="${y - 3}" width="${W}" height="${rowH}"/>
      <text x="${m.l - 8}" y="${y + bh / 2 + 4}" text-anchor="end">${esc(k)}</text>
      <path class="mark" d="M${m.l},${y}H${m.l + w - 4}Q${m.l + w},${y} ${m.l + w},${y + 4}V${y + bh - 4}Q${m.l + w},${y + bh} ${m.l + w - 4},${y + bh}H${m.l}Z" fill="${color}"/>
      <text x="${m.l + w + 6}" y="${y + bh / 2 + 4}">${fmt(v)}</text></g>`;
  });
  el.innerHTML = svg + "</svg>";
  bindTips(el);
}

function vBars(el, pairs, color = "var(--series-1)", fmt = (v) => v) {
  if (!pairs.some(([, v]) => v > 0)) { el.innerHTML = `<div class="empty">No data yet.</div>`; return; }
  const W = Math.max(el.clientWidth, 280), H = 200, m = { t: 18, r: 8, b: 26, l: 8 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b, max = niceMax(Math.max(...pairs.map(([, v]) => v)));
  const bw = iw / pairs.length, w = Math.min(56, bw * 0.6);
  let svg = `<svg width="${W}" height="${H}" role="img">`;
  pairs.forEach(([k, v], i) => {
    const h = (v / max) * ih, x = m.l + i * bw + (bw - w) / 2, y = m.t + ih - h;
    svg += `<g data-tip="${esc(`${k}: <b>${fmt(v)}</b>`)}"><rect class="hit" x="${m.l + i * bw}" y="0" width="${bw}" height="${H}"/>
      <path class="mark" d="${barPath(x, y, w, h)}" fill="${color}"/>
      <text x="${x + w / 2}" y="${y - 5}" text-anchor="middle">${fmt(v)}</text>
      <text x="${x + w / 2}" y="${H - 8}" text-anchor="middle">${esc(k)}</text></g>`;
  });
  svg += `<line class="axis" x1="${m.l}" x2="${W - m.r}" y1="${m.t + ih}" y2="${m.t + ih}"/></svg>`;
  el.innerHTML = svg;
  bindTips(el);
}

async function loadAnalytics() {
  const a = await api(`/api/analytics?days=${state.days}`);
  const k = a.kpis;
  const kpis = [
    ["Agent runs", k.runs], ["Items covered", k.items_covered], ["Success rate", pct(k.success_rate)],
    ["Human acceptance", k.acceptance_rate == null ? "—" : `${pct(k.acceptance_rate)} <span class="muted" style="font-size:12px">of ${k.judged}</span>`],
    ["Avg review score", k.avg_review_score ?? "—"], ["Claude spend", money(k.cost)], ["Runs using Claude", pct(k.llm_share)],
  ];
  if (a.repo && !a.repo.error) kpis.push(["Open PRs / issues", `${a.repo.open_prs} / ${a.repo.open_issues}`]);
  $("#kpis").innerHTML = kpis.map(([l, v]) => `<div class="kpi"><div class="k">${l}</div><div class="v">${v}</div></div>`).join("");

  stackedBars($("#ch-runs"), a.runs_per_day, AGENTS, SERIES);
  hBars($("#ch-cat"), a.triage_categories);
  vBars($("#ch-prio"), ["P0", "P1", "P2", "P3"].map((p) => [p, (a.triage_priorities.find(([q]) => q === p) || [0, 0])[1]]));
  vBars($("#ch-sev"), a.review_severity);
  hBars($("#ch-rule"), a.review_rules);
  if (a.repo?.error) $("#ch-age").innerHTML = `<div class="empty">${esc(a.repo.error)}</div>`;
  else vBars($("#ch-age"), a.repo.pr_age);
  const costRows = a.cost_per_day.map((d) => ({ date: d.date, cost: d.cost }));
  stackedBars($("#ch-cost"), costRows, ["cost"], { cost: "var(--series-1)" }, (v) => `$${(+v).toFixed(2)}`);
  $("#ch-cost .legend")?.remove();

  $("#agent-table").innerHTML = `<div class="table-wrap" style="border:0"><table class="items agent-table"><thead><tr>
      <th>Agent</th><th>Runs</th><th>Errors</th><th>p50 latency</th><th>p90 latency</th><th>Tokens</th><th>Spend</th><th>Acceptance</th><th>Posted</th></tr></thead><tbody>
    ${AGENTS.map((n) => { const s = a.by_agent[n]; return `<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${SERIES[n]};margin-right:6px"></i>${n}</td>
      <td>${s.runs}</td><td>${s.errors}</td><td>${ms(s.p50_ms)}</td><td>${ms(s.p90_ms)}</td><td>${s.tokens.toLocaleString()}</td>
      <td>${money(s.cost)}</td><td>${pct(s.acceptance)}</td><td>${s.posted}</td></tr>`; }).join("")}</tbody></table></div>`;
}

// ---------- wiring ----------
function show(view) {
  $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $$(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
  location.hash = view;
  if (view === "runs") loadRuns();
  if (view === "analytics") loadAnalytics().catch((e) => toast(e.message));
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
function seg(id, attr, fn) {
  $$(`#${id} button`).forEach((b) => b.addEventListener("click", () => {
    $$(`#${id} button`).forEach((x) => x.classList.toggle("active", x === b)); fn(b.dataset[attr]);
  }));
}
seg("kind-filter", "kind", (v) => { state.kind = v; renderItems(); });
seg("agent-filter", "agent", (v) => { state.agent = v; loadRuns(); });
seg("range-filter", "days", (v) => { state.days = +v; loadAnalytics(); });
$("#search").addEventListener("input", (e) => { state.q = e.target.value; renderItems(); });
$("#items-body").addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]"); if (b) return runAgent(b.dataset.act, b.dataset.n, b);
  const r = e.target.closest("[data-run]"); if (r) openRun(+r.dataset.run);
});
$("#runs-body").addEventListener("click", (e) => { const r = e.target.closest("[data-run]"); if (r) openRun(+r.dataset.run); });
$("#drawer-close").addEventListener("click", () => $("#drawer").close());
$("#drawer").addEventListener("click", (e) => { if (e.target.id === "drawer") $("#drawer").close(); });
$("#btn-hygiene").addEventListener("click", async (e) => {
  e.target.disabled = true;
  try { openRun(await api("/api/run/hygiene", { method: "POST" })); } catch (err) { toast(err.message); }
  e.target.disabled = false;
});
$("#btn-batch").addEventListener("click", async () => {
  try {
    const r = await api("/api/batch/triage?limit=10", { method: "POST" });
    toast(r.queued.length ? `Triaging ${r.queued.length} items in the background` : "Everything open is already triaged");
    const poll = setInterval(async () => {
      const s = await loadStatus();
      if (!s.batch.running) { clearInterval(poll); loadItems(); }
    }, 2500);
  } catch (e) { toast(e.message); }
});
let resizeT; addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => { if (!$("#view-analytics").hidden) loadAnalytics(); }, 200); });

const viewFromHash = () => (["inbox", "runs", "analytics"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "inbox");
addEventListener("hashchange", () => { if ($(`#view-${viewFromHash()}`).hidden) show(viewFromHash()); });

loadStatus().then(loadItems).catch((e) => toast(e.message));
show(viewFromHash());
