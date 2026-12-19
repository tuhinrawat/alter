// richtext-frontier.js - the Frontier panel of the right sidebar (local add-on). Level, provider (OpenRouter, Claude API,
// or your Claude plan through the Claude Code CLI), keys (typed here by you, stored in Windows Credential Manager, never
// shown again), models with live prices, privacy, budgets with spending, this project's opt-in, a connection test, and
// the log of every call with exactly what was sent.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const money = (v) => (v < 0.01 && v > 0 ? "$" + v.toFixed(4) : "$" + (v || 0).toFixed(2));
  async function api(path, body) {
    const r = await fetch(BASE + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const say = (k, t, x) => (typeof toast === "function" ? toast(k, t, x, 6000) : alert(t + "\n" + x));
  const LEVELS = {off: ["Off", "Never sends anything."], on_demand: ["On demand", "Only when you click a Claude or frontier button."],
                  light: ["Light", "A final check when Qwen changes code, and help when it is stuck."],
                  full: ["Full", "Also plans hard tasks and checks risky actions."]};
  const PROVIDERS = {openrouter: ["OpenRouter", "One key, many models; billed per token by OpenRouter."],
                     anthropic: ["Claude API", "Your Anthropic API key; billed per token by Anthropic."],
                     claude_cli: ["Claude plan", "Your Claude subscription through the Claude Code CLI; no per-token charge here."],
                     openai: ["OpenAI API", "GPT models; billed per token by OpenAI."],
                     gemini: ["Gemini API", "Google's Gemini models with an AI Studio key."],
                     custom: ["Other API", "Any OpenAI-compatible API."],
                     gemini_cli: ["Gemini plan", "Your Google plan through the Gemini CLI; no per-token charge here."]};
  let st = null, models = {}, logRows = [], pool = null, learnData = null;

  const pane = W.StrataSidebar.register({id: "frontier", icon: "◍", title: "Frontier", mount(el) {
    el.innerHTML = `<div data-f="body"><div class="rt-sb__empty">Loading…</div></div>`;
    el.addEventListener("change", onChange);
    el.addEventListener("click", onClick);
  }, show: () => load()});

  async function load() {
    const proj = W.StrataCode && W.StrataCode.project && W.StrataCode.project();
    try {
      st = await api("/frontier/status" + (proj ? "?project=" + encodeURIComponent(proj.root) : ""));
      const prov = st.settings.provider;
      if (!models[prov]) models[prov] = (await api("/frontier/models?provider=" + prov)).models;
      logRows = (await api("/frontier/log")).calls;
      pool = await api("/frontier/pool");
      learnData = await api("/frontier/learning").catch(() => null);
    } catch (e) { pane.el.querySelector('[data-f="body"]').innerHTML = `<div class="rt-sb__empty">The terminal host is not reachable: ${E(e.message)}</div>`; return; }
    draw(proj);
  }
  function modelOptions(prov, current) {
    const list = models[prov] || [];
    let opts = list.filter((m) => !/(:free|:extended)$/.test(m.id) || m.id === current);
    if (prov === "openrouter") opts = opts.filter((m) => m.id === current || /^(anthropic|openai|google|deepseek|qwen|x-ai|mistralai|meta-llama|moonshotai)\//.test(m.id));
    if (!opts.some((m) => m.id === current)) opts.unshift({id: current, name: current, in: null, out: null});
    return opts.map((m) => `<option value="${E(m.id)}"${m.id === current ? " selected" : ""}>${E(m.id || "Pick a model…")}${m.in != null && prov !== "claude_cli" ? ` · $${m.in}/$${m.out} per M` : ""}</option>`).join("");
  }
  function bar(label, used, limit) {
    const pct = limit ? Math.min(100, (100 * used) / limit) : 0;
    return `<div class="rt-meter"><div class="rt-meter__top"><span>${E(label)}</span><span>${money(used)} of <input class="rt-f__budget" data-budget="${label.toLowerCase().split(" ")[0]}" type="number" min="0" step="0.5" value="${limit}"></span></div>
      <div class="rt-meter__bar"><div style="width:${pct.toFixed(1)}%" class="${pct >= 90 ? "rt-meter--warn" : ""}"></div></div></div>`;
  }
  function providersHtml(s) {
    const provs = st.providers || [];
    const order = (st.chain || []).concat(provs.map((x) => x.id).filter((id) => !(st.chain || []).includes(id)));
    return order.map((id) => provs.find((x) => x.id === id)).filter(Boolean).map((x) => {
      const prim = x.id === s.provider, rest = x.resting;
      const badge = rest ? `<span class="rt-pv__b rt-pv__b--bad">Resting: ${E(rest.why)} · until ${new Date(rest.until * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"})}</span>`
        : x.disabled ? `<span class="rt-pv__b">Off</span>` : x.ready ? `<span class="rt-pv__b rt-pv__b--ok">${prim ? "Primary · ready" : "Ready"}</span>`
        : `<span class="rt-pv__b rt-pv__b--warn">${E(x.why === "no key" ? "No key yet" : x.why === "not installed" ? "Not installed" : x.why)}</span>`;
      const body = x.kind === "key" ? (x.id === "custom" ? customHtml(s) : "") + keyBlock(x.id)
        : x.installed ? `<div class="rt-f__note">Found on this PC.${x.id === "claude_cli" ? " Signed out? Run: claude auth login" : " Signed out? Run: gemini (then sign in with Google)"}</div>`
        : `<div class="rt-f__note">Install: <code>${E(x.install || "")}</code></div>`;
      const mods = (x.ready || (x.kind === "key" && st.keys[x.id] && st.keys[x.id].set) || x.installed) && x.id !== s.provider ? `
        <div class="rt-pv__models"><label>Judge <select class="rt-f__sel" data-pmodel="${x.id}" data-role="judge">${modelOptions(x.id, x.models.judge)}</select></label>
          <label>Checker <select class="rt-f__sel" data-pmodel="${x.id}" data-role="checker">${modelOptions(x.id, x.models.checker)}</select></label>
          ${models[x.id] ? "" : `<button type="button" class="rt-f__btn" data-pmodels="${x.id}">Load its models</button>`}</div>` : "";
      return `<details class="rt-pv${prim ? " rt-pv--prim" : ""}"${!x.ready && !prim ? "" : " open"}><summary><b>${E(x.label)}</b>${badge}</summary>
        <div class="rt-f__note">${E(x.note)}${x.help ? ` <a href="${E(x.help)}" target="_blank" rel="noopener">Get a key</a>` : ""}</div>
        ${body}${mods}
        <div class="rt-pv__acts">
          ${!prim && x.ready ? `<button type="button" class="rt-f__btn" data-pprimary="${x.id}">Make primary</button>` : ""}
          <button type="button" class="rt-f__btn" data-pmove="${x.id}" data-dir="-1" title="Earlier in the order">↑</button>
          <button type="button" class="rt-f__btn" data-pmove="${x.id}" data-dir="1" title="Later in the order">↓</button>
          <button type="button" class="rt-f__btn" data-poff="${x.id}">${x.disabled ? "Turn on" : "Turn off"}</button>
          ${x.ready ? `<button type="button" class="rt-f__btn" data-ptest="${x.id}">Test</button>` : ""}
          ${rest ? `<button type="button" class="rt-f__btn" data-prest="${x.id}">Try now</button>` : ""}
          <span class="rt-f__note" data-ptest-out="${x.id}"></span></div></details>`;
    }).join("");
  }
  function customHtml(s) {
    const c = s.custom || {};
    return `<div class="rt-pv__custom"><input class="st-input" data-custom="name" placeholder="Name (e.g. DeepSeek)" value="${E(c.name || "")}">
      <input class="st-input" data-custom="base" placeholder="https://api.deepseek.com/v1" value="${E(c.base || "")}" spellcheck="false">
      <label>$ per million tokens in <input class="rt-f__budget" type="number" step="0.01" min="0" data-custom="in" value="${c.in || 0}"></label>
      <label>out <input class="rt-f__budget" type="number" step="0.01" min="0" data-custom="out" value="${c.out || 0}"></label></div>`;
  }
  function keyBlock(prov) {
    const k = st.keys[prov] || {set: false};
    return k.set ? `<div class="rt-sbrow"><span class="rt-sbrow__main"><b>Key saved</b><span>ends in …${E(k.last4)} · in Windows Credential Manager</span></span>
        <button type="button" class="rt-f__btn" data-key-remove="${prov}">Remove</button></div>`
      : `<div class="rt-f__keyrow"><input type="password" class="st-input" autocomplete="off" spellcheck="false" data-key-input="${prov}" placeholder="Paste your ${E((PROVIDERS[prov] || [prov])[0])} key">
        <button type="button" class="rt-f__btn rt-f__btn--main" data-key-save="${prov}">Save</button></div>
        <div class="rt-f__note">It is stored in Windows Credential Manager and never shown again.</div>`;
  }
  const DIFF = ["easy", "medium", "hard"];
  function poolHtml(prov) {
    if (!pool) return "";
    const short = (x) => x.split("/").pop();
    const stat = (mdl) => pool.stats.filter((r) => r.model === mdl);
    return `<label class="rt-f__lab">Judges <span>plans, final checks, rescues - one is picked per task</span></label>
      ${pool.pool.map((p, k) => `<div class="rt-judge"><div class="rt-judge__top"><b class="rt-mono">${E(short(p.model))}</b>
        <span class="rt-judge__chips">${DIFF.map((d) => `<button type="button" class="rt-chip${p.for.includes(d) ? " rt-chip--on" : ""}" data-pool-toggle="${k}" data-d="${d}" aria-pressed="${p.for.includes(d)}">${d}</button>`).join("")}</span>
        <button type="button" class="rt-f__x" data-pool-drop="${k}" aria-label="Take ${E(p.model)} out of the judges">✕</button></div>
        ${stat(p.model).length ? `<div class="rt-judge__stats">${stat(p.model).map((r) => `${r.difficulty}: ${r.checks} check(s), ${r.good} real issue(s), ${r.bad} wrong, ${r.passes} pass · avg $${r.avg_cost.toFixed(4)}`).join("<br>")}</div>` : `<div class="rt-judge__stats">No results yet</div>`}</div>`).join("")}
      <div class="rt-f__keyrow"><select class="rt-f__sel" data-pool-new>${modelOptions(prov, "")}</select><button type="button" class="rt-f__btn" data-pool-add>Add judge</button></div>
      <label class="rt-f__lab">Choosing <span>which judge runs</span></label>
      <select class="rt-f__sel" data-pool-routing><option value="learn"${pool.routing === "learn" ? " selected" : ""}>Learn from results (recommended)</option>
        <option value="fixed"${pool.routing === "fixed" ? " selected" : ""}>Fixed: first judge allowed for the difficulty</option></select>
      <div class="rt-f__note">Next pick: ${DIFF.map((d) => `${d} → <b>${E(short(pool.next[d]))}</b>`).join(" · ")}. Learning counts issues Qwen fixed or you applied as right, issues you kept as wrong, and weighs the cost; it sometimes tries a judge with little data.</div>`;
  }
  async function savePool(next, routing) {
    try { pool = {...pool, ...(await api("/frontier/pool", {pool: next, routing}))}; await load(); } catch (e) { say("warn", "Could not save the judges", e.message); }
  }
  const TABS = [["overview", "Overview"], ["providers", "Providers"], ["judges", "Judges"], ["learning", "Learning"],
                ["activity", "Activity"], ["settings", "Settings"]];
  let tab = (() => { try { return localStorage.getItem("strata.frontier.tab") || "overview"; } catch (e) { return "overview"; } })();
  function draw(proj) {
    const s = st.settings, sp = st.spend, prov = s.provider, m = s.models[prov];
    const pinfo = (st.providers || []).find((x) => x.id === prov) || {};
    const ready = !!pinfo.ready;
    const provs = st.providers || [];
    const label = (id) => E((PROVIDERS[id] || [id])[0]);
    let html = `<div class="rt-ft__tabs" role="tablist">${TABS.map(([k, v]) => `<button type="button" role="tab" data-ftab="${k}" aria-selected="${k === tab}">${v}</button>`).join("")}</div>`;
    if (tab === "overview") {
      const answering = (st.chain || []).find((id) => !(provs.find((x) => x.id === id) || {}).resting);
      html += `<div class="rt-ft__card">
          <div class="rt-ft__h">How much to use the frontier model</div>
          <div class="rt-ft__seg">${Object.entries(LEVELS).map(([k, v]) => `<button type="button" data-level="${k}" aria-pressed="${k === s.level}">${v[0]}</button>`).join("")}</div>
          <div class="rt-f__note">${E(LEVELS[s.level][1])}</div></div>
        <div class="rt-ft__card">
          <div class="rt-ft__h">Who answers</div>
          <div class="rt-ft__now">${answering ? `<span class="rt-dot"></span><b>${label(answering)}</b> answers now` : `<span class="rt-dot rt-dot--bad"></span><b>No provider is available</b>`}</div>
          <div class="rt-ft__chain">${(st.chain || []).map((id, i) => { const x = provs.find((y) => y.id === id) || {};
            return `<span class="rt-ft__chip${x.resting ? " rt-ft__chip--rest" : ""}" title="${x.resting ? E("Resting: " + x.resting.why) : "Ready"}">${i + 1}. ${label(id)}${x.resting ? " · resting" : ""}</span>`; }).join("")}</div>
          <button type="button" class="rt-ft__link" data-ftab="providers">Manage providers →</button></div>
        <div class="rt-ft__card"><div class="rt-ft__h">Spending</div>${bar("Month", sp.month, s.budgets.month)}${bar("Day", sp.day, s.budgets.day)}
          ${Object.keys(st.spend_split || {}).length ? `<div class="rt-ft__split">${Object.entries(st.spend_split).sort((a, b) => b[1].cost - a[1].cost)
            .map(([k, v]) => `<div><span>${E(k)}</span><b>${money(v.cost)}</b><small>${v.calls} call${v.calls === 1 ? "" : "s"}</small></div>`).join("")}</div>` : ""}
          <div class="rt-f__note">This month, by where it went. The limits count all of it. Change them in <button type="button" class="rt-ft__link" data-ftab="settings">Settings</button>.</div></div>
        <div data-f="metrics"></div>
        <div class="rt-ft__card"><div class="rt-ft__h">Switches</div>
          <label class="rt-f__chk"><input type="checkbox" data-set="chat_checks"${s.chat_checks !== false ? " checked" : ""}> Fact-check chat answers with prices, numbers, dates, or medical, legal or financial claims</label>
          <label class="rt-f__chk"><input type="checkbox" data-set="falsify"${s.falsify !== false ? " checked" : ""}> After a check passes, Qwen runs the judge's falsification tests (free, on this PC)</label>
          <label class="rt-f__chk"><input type="checkbox" data-set="failover"${s.failover !== false ? " checked" : ""}> Switch provider automatically when one fails</label></div>`;
    } else if (tab === "providers") {
      html += `<div class="rt-f__note">Add every key or subscription you have. Alter uses them in this order; one that runs out of credit,
          refuses its key, hits a limit or is down rests for a while and the same request goes to the next.</div>
        <div class="rt-ft__chain">${(st.chain || []).map((id, i) => `<span class="rt-ft__chip">${i + 1}. ${label(id)}</span>`).join("") || `<span class="rt-f__note">Nothing is set up yet.</span>`}</div>
        ${providersHtml(s)}`;
    } else if (tab === "judges") {
      html += `<div class="rt-f__note">The judges for <b>${label(prov)}</b>, your primary provider. Other providers use the same model family when they have it, otherwise their own judge (Providers tab).</div>
        ${poolHtml(prov)}
        <label class="rt-f__lab">Checker <span>quick, cheap checks (risk advice)</span></label><select class="rt-f__sel" data-model="checker">${modelOptions(prov, m.checker)}</select>`;
      if (prov === "openrouter") html += `<div class="rt-sb__sec">Privacy on OpenRouter</div>
        <label class="rt-f__chk"><input type="checkbox" data-set="openrouter_no_data_collection"${s.openrouter_no_data_collection ? " checked" : ""}> Only providers that don't collect your data</label>
        <label class="rt-f__chk"><input type="checkbox" data-set="openrouter_zdr"${s.openrouter_zdr ? " checked" : ""}> Zero data retention only (stricter; fewer models)</label>`;
    } else if (tab === "learning") {
      html += learningHtml(s).replace(`<div class="rt-sb__sec">Learning</div>`, "");
    } else if (tab === "activity") {
      html += `<div class="rt-ft__card"><div class="rt-ft__h">Test the primary provider</div>
          <button type="button" class="rt-f__btn" data-test${ready ? "" : " disabled"}>Test the connection</button>
          <span class="rt-f__note" data-test-out>${prov.endsWith("_cli") ? "Uses a little of your plan." : "Costs a tiny fraction of a cent."}</span></div>
        <div class="rt-sb__sec">Recent calls <span class="rt-ft__muted">click one to see exactly what was sent</span></div>
        ${logRows.length ? logRows.slice(0, 40).map((r) => `<button type="button" class="rt-sbrow" data-sent="${E(r.id)}">
          <span class="rt-dot ${r.ok ? "" : "rt-dot--bad"}"></span><span class="rt-sbrow__main"><b>${E(r.purpose)} · ${E(String(r.model || "").split("/").pop())}</b>
          <span>${new Date(r.time * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"})} · ${label(r.provider || "")}${(r.failover_from || []).length ? " (after " + r.failover_from.map(label).join(", ") + ")" : ""} · ${r.ok ? `${r.in} in / ${r.out} out` : E(String(r.error || "failed").slice(0, 90))}</span></span>
          <span class="rt-sbrow__side">${money(r.cost)}</span></button>`).join("") : `<div class="rt-sb__empty">Nothing sent yet.</div>`}
        <div data-f="sent"></div>`;
    } else {
      html += `<div class="rt-sb__sec">Budgets</div>${bar("Month", sp.month, s.budgets.month)}${bar("Day", sp.day, s.budgets.day)}
        <div class="rt-f__note">Each Code mode session may also spend up to <input class="rt-f__budget" data-budget="session" type="number" min="0" step="0.25" value="${s.budgets.session}">. A call that would go over any limit is not sent.</div>`;
      if (proj) {
        const pj = st.project || {allowed: false, exclude: []};
        html += `<div class="rt-sb__sec">This project · ${E(proj.name)}</div>
          <label class="rt-f__chk"><input type="checkbox" data-project-allow${pj.allowed ? " checked" : ""}> Allow sending this project's code to the frontier model</label>
          <div class="rt-f__note">Never sent (one pattern per line):</div>
          <textarea class="st-input rt-f__ex" data-project-exclude rows="3" spellcheck="false">${E((pj.exclude || []).join("\n"))}</textarea>`;
      } else html += `<div class="rt-sb__sec">Projects</div><div class="rt-f__note">Open a project in Code mode to allow or block it. Projects start blocked.</div>`;
    }
    pane.el.querySelector('[data-f="body"]').innerHTML = html;
    W.StrataSidebar.badge("frontier", 0);
    W.StrataSidebar.sub(`${money(sp.month)} this month · ${LEVELS[s.level][0]}`);
  }
  function learningHtml(s) {
    const L = learnData;
    if (!L) return "";
    const outs = L.by_outcome || {}, kinds = L.by_kind || {};
    const gl = (L.global_lessons || []), cl = (L.chat_lessons || []);
    const row = (l, kind) => `<div class="rt-learn__l${l.retired ? " rt-learn__l--off" : ""}"><span>${E(l.text)}</span>
      <small>${l.retired ? E(l.retired_why || "retired") : l.active ? `in use${l.fired ? ` · used ${l.fired}×` : ""}${l.repeats ? ` · mistake came back ${l.repeats}×` : ""}${l.projects ? ` · from ${l.projects} projects` : ""}` : `candidate (${l.count || 1}×)`}</small>
      <span class="rt-learn__acts">${l.active && !l.retired ? `<button type="button" class="rt-f__x" data-lesson-act="deactivate" data-kind="${kind}" data-id="${E(l.id)}" title="Stop using">⏸</button>`
        : `<button type="button" class="rt-f__x" data-lesson-act="activate" data-kind="${kind}" data-id="${E(l.id)}" title="Use it">▶</button>`}
        <button type="button" class="rt-f__x" data-lesson-act="delete" data-kind="${kind}" data-id="${E(l.id)}" title="Delete">✕</button></span></div>`;
    const trend = L.trend || [];
    const maxc = Math.max(0.01, ...trend.map((w) => w.calls_per_task));
    return `<div class="rt-sb__sec">Learning</div>
      <div class="rt-f__note">Every frontier correction is kept as a <b>case</b>. Fixes that keep coming back become <b>lessons</b> Qwen follows;
        lessons that stop helping retire; past fixes are reused before paying again; and the check gate learns how often checks find something.</div>
      <div class="rt-learn__stats">
        <div><b>${L.cases}</b><span>cases</span></div>
        <div><b>${(outs.fixed || 0) + (outs.helped || 0)}</b><span>fixed or helped</span></div>
        <div><b>${outs.held || 0}</b><span>passes confirmed by tests</span></div>
        <div><b>${L.reused_hints || 0}</b><span>paid calls saved by memory</span></div></div>
      <div class="rt-f__note">${Object.entries(kinds).map(([k, n]) => `${n} ${E(k)}`).join(" · ") || "No cases yet."}</div>
      <div class="rt-f__lab">Frontier calls per task, by week <span>should fall as Alter learns</span></div>
      <div class="rt-learn__trend">${trend.length ? trend.map((w) => `<div title="${E(w.week)}: ${w.tasks} task(s), ${w.calls} call(s), $${w.cost}"><i style="height:${Math.max(4, 44 * w.calls_per_task / maxc)}px"></i><span>${w.calls_per_task}</span></div>`).join("") : `<span class="rt-f__note">No Code mode tasks yet.</span>`}</div>
      <div class="rt-f__lab">When a check is worth it <span>learned from real results</span></div>
      <div class="rt-f__note">${(L.calibration || []).map((c) => `${c.difficulty}: ${c.n} check(s), ${c.found} found something → ${Math.round(c.rate * 100)}%`).join(" · ")}</div>
      <div class="rt-f__lab">Message sizes, last 30 days <span>average per call</span></div>
      <div class="rt-f__note">${(L.per_purpose || []).filter((a) => a.purpose !== "connection test").map((a) => `${E(a.purpose)}: ${a.avg_in} in / ${a.avg_out} out · $${a.avg_cost}${a.effort ? ` · ${E(a.effort)} effort` : ""}`).join("<br>") || "No calls yet."}</div>
      <div class="rt-f__lab">Lessons for every project <span>${gl.filter((l) => l.active && !l.retired).length} in use</span></div>
      ${gl.length ? gl.slice(0, 12).map((l) => row(l, "global")).join("") : `<div class="rt-f__note">A project lesson that turns up in a second project is promoted here.</div>`}
      <div class="rt-f__lab">Chat lessons <span>from fact checks</span></div>
      ${cl.length ? cl.slice(0, 12).map((l) => row(l, "chat")).join("") : `<div class="rt-f__note">None yet: a correction that comes back twice becomes a rule for chat answers.</div>`}
      <button type="button" class="rt-f__btn" data-export>Download training data (JSONL)</button>
      <div class="rt-f__note">Pairs of what Qwen did and what fixed it, for teaching a local model later. Stays on this PC unless you share it.</div>`;
  }
  async function saveSettings(patch) {
    try { await api("/frontier/settings", patch); await load(); } catch (e) { say("warn", "Could not save", e.message); }
  }
  async function onChange(e) {
    const t = e.target;
    if (t.dataset.set === "level" || t.dataset.set === "provider") return saveSettings({[t.dataset.set]: t.value});
    if (t.dataset.set === "failover") return saveSettings({failover: t.checked});
    if (t.dataset.set) return saveSettings({[t.dataset.set]: t.checked});
    if (t.dataset.model) return saveSettings({models: {[st.settings.provider]: {[t.dataset.model]: t.value}}});
    if (t.dataset.pmodel) return saveSettings({models: {[t.dataset.pmodel]: {...(st.settings.models[t.dataset.pmodel] || {}), [t.dataset.role]: t.value}}});
    if (t.dataset.custom) {
      const c = {...(st.settings.custom || {})};
      c[t.dataset.custom] = t.type === "number" ? parseFloat(t.value) || 0 : t.value.trim();
      return saveSettings({custom: c});
    }
    if (t.hasAttribute("data-pool-routing")) return savePool(pool.pool, t.value);
    if (t.dataset.budget) { const v = parseFloat(t.value); if (v >= 0) return saveSettings({budgets: {[t.dataset.budget]: v}}); }
    if (t.hasAttribute("data-project-allow") || t.hasAttribute("data-project-exclude")) {
      const proj = W.StrataCode.project();
      const allow = pane.el.querySelector("[data-project-allow]").checked;
      if (t.hasAttribute("data-project-allow") && allow && !confirm(`Allow Strata to send code from ${proj.name} to ${PROVIDERS[st.settings.provider][0]}? Secrets are removed first and excluded files are never sent.`)) { t.checked = false; return; }
      const exclude = pane.el.querySelector("[data-project-exclude]").value.split("\n");
      try { await api("/frontier/project", {project: proj.root, allowed: allow, exclude}); await load(); } catch (err) { say("warn", "Could not save", err.message); }
    }
  }
  async function onClick(e) {
    const ft = e.target.closest("[data-ftab]");
    if (ft) { tab = ft.dataset.ftab; try { localStorage.setItem("strata.frontier.tab", tab); } catch (err) {} draw(W.StrataCode && W.StrataCode.project && W.StrataCode.project()); return; }
    const lv = e.target.closest("[data-level]");
    if (lv) return saveSettings({level: lv.dataset.level});
    const la = e.target.closest("[data-lesson-act]");
    if (la) {
      const path = la.dataset.kind === "chat" ? "/frontier/chat-lessons" : "/frontier/global-lessons";
      try { await api(path, {action: la.dataset.lessonAct, id: la.dataset.id}); await load(); } catch (err) { say("warn", "Could not change the lesson", err.message); }
      return;
    }
    if (e.target.closest("[data-export]")) {
      try {
        const d = await api("/frontier/export");
        const blob = new Blob([(d.rows || []).map((r) => JSON.stringify(r)).join("\n") + "\n"], {type: "application/jsonl"});
        const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "alter-training-cases.jsonl"; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        say("ok", "Training data", `${(d.rows || []).length} example(s) saved to your downloads.`);
      } catch (err) { say("warn", "Could not export", err.message); }
      return;
    }
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.poolToggle != null) {
      const next = pool.pool.map((p) => ({...p, for: [...p.for]})), p = next[+t.dataset.poolToggle], d = t.dataset.d;
      p.for = p.for.includes(d) ? p.for.filter((x) => x !== d) : [...p.for, d];
      if (!p.for.length) return say("info", "Keep at least one", "A judge needs at least one difficulty; take it out instead.");
      return savePool(next);
    }
    if (t.dataset.poolDrop != null) {
      if (pool.pool.length <= 1) return say("info", "Keep one judge", "Add another judge before taking this one out.");
      return savePool(pool.pool.filter((_, k) => k !== +t.dataset.poolDrop));
    }
    if (t.hasAttribute("data-pool-add")) {
      const m = pane.el.querySelector("[data-pool-new]").value;
      if (!m || pool.pool.some((p) => p.model === m)) return;
      return savePool([...pool.pool, {model: m, for: ["medium"]}]);
    }
    if (t.dataset.pmodels) {
      try { models[t.dataset.pmodels] = (await api("/frontier/models?provider=" + t.dataset.pmodels)).models; draw(W.StrataCode && W.StrataCode.project && W.StrataCode.project()); }
      catch (err) { say("warn", "Could not list its models", err.message); }
      return;
    }
    if (t.dataset.pprimary) return saveSettings({provider: t.dataset.pprimary});
    if (t.dataset.poff) {
      const off = new Set(st.settings.disabled || []);
      off.has(t.dataset.poff) ? off.delete(t.dataset.poff) : off.add(t.dataset.poff);
      return saveSettings({disabled: [...off]});
    }
    if (t.dataset.pmove) {
      const ids = (st.providers || []).map((x) => x.id), cur = (st.settings.chain || []).filter((x) => ids.includes(x));
      const order = cur.concat(ids.filter((x) => !cur.includes(x)));
      const i = order.indexOf(t.dataset.pmove), j = i + +t.dataset.dir;
      if (j < 0 || j >= order.length) return;
      [order[i], order[j]] = [order[j], order[i]];
      return saveSettings({chain: order});
    }
    if (t.dataset.prest) { await api("/frontier/provider-rest", {provider: t.dataset.prest}); return load(); }
    if (t.dataset.ptest) {
      const out = pane.el.querySelector(`[data-ptest-out="${t.dataset.ptest}"]`);
      t.disabled = true; out.textContent = "Asking…";
      try {
        const r = await api("/frontier/provider-test", {provider: t.dataset.ptest});
        out.textContent = r.ok ? `Works: ${r.model}, ${r.secs} s, ${money(r.cost || 0)}` : `Failed${r.reason ? " (" + r.reason + ")" : ""}: ${r.error}`;
        out.className = "rt-f__note " + (r.ok ? "rt-f__ok" : "rt-f__bad");
      } catch (err) { out.textContent = "Failed: " + err.message; }
      t.disabled = false;
      return;
    }
    if (t.dataset.keySave) {
      const inp = pane.el.querySelector(`[data-key-input="${t.dataset.keySave}"]`);
      const key = inp.value.trim(); inp.value = "";
      if (!key) return;
      try { await api("/frontier/key", {provider: t.dataset.keySave, key}); say("success", "Key saved", "Stored in Windows Credential Manager."); await load(); }
      catch (err) { say("warn", "Key not saved", err.message); }
    } else if (t.dataset.keyRemove) {
      if (!confirm("Remove this key from Credential Manager?")) return;
      await api("/frontier/key", {provider: t.dataset.keyRemove, delete: true}); await load();
    } else if (t.hasAttribute("data-test")) {
      const out = pane.el.querySelector("[data-test-out]");
      t.disabled = true; out.textContent = "Asking…";
      try {
        const r = await api("/frontier/test", {});
        out.textContent = r.ok ? `Works: "${r.text.trim()}" from ${r.model} in ${r.secs} s · ${money(r.cost)}` : `Failed: ${r.error}`;
        out.className = "rt-f__note " + (r.ok ? "rt-f__ok" : "rt-f__bad");
        logRows = (await api("/frontier/log")).calls;
      } catch (err) { out.textContent = "Failed: " + err.message; }
      t.disabled = false;
    } else if (t.dataset.sent) {
      const box = pane.el.querySelector('[data-f="sent"]');
      try {
        const d = await api("/frontier/sent?id=" + encodeURIComponent(t.dataset.sent));
        box.innerHTML = `<div class="rt-sb__sec">Exactly what was sent · ${E(d.purpose)}</div>
          <div class="rt-f__note">${E(d.provider)} · ${E(d.model)} · ${d.removed && d.removed.length ? "removed: " + E(d.removed.join(", ")) : "no secrets found"}</div>
          ${d.system ? `<pre class="rt-f__pre"><b>System</b>\n${E(d.system)}</pre>` : ""}<pre class="rt-f__pre">${E(d.user)}</pre>
          ${d.answer ? `<div class="rt-sb__sec">Answer</div><pre class="rt-f__pre">${E(d.answer)}</pre>` : ""}`;
        box.scrollIntoView({block: "start", behavior: "smooth"});
      } catch (err) { say("warn", "Could not open it", err.message); }
    }
  }
  W.StrataFrontier = {async openSent(id) {          // from a status bar: show exactly what was sent, in the Frontier panel
    W.StrataSidebar.show("frontier");
    await load();
    const b = pane.el.querySelector(`[data-sent="${CSS.escape(id)}"]`);
    if (b) b.click();
  }};
  setInterval(() => { if (W.StrataSidebar.isOpen("frontier")) { api("/frontier/log").then((d) => { if (d.calls.length !== logRows.length) load(); }).catch(() => {}); } }, 5000);
})(window);
