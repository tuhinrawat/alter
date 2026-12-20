// richtext-integrations.js - the Integrations panel (local add-on): connectors (MCP servers) and skills, in one place.
// Connected: what the chat can use now, with live status from Strata, on/off switches, Test, keys and Remove.
// Catalog:   curated connectors, each with a review card (what it can access, what it sends) before it is added.
// Skills:    install from a GitHub link, a zip or by writing one; the model loads a skill only when a task needs it.
// Your own:  any MCP server by address or command.
// Keys are typed here once and kept in Windows Credential Manager; the page only ever sees whether one is set.
// Strata reads tools when a model loads, so changes wait for "Reload now" (about 30 s).
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const BASE = () => W.StrataHostBase || "http://127.0.0.1:8092";
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  async function api(path, body) {
    const r = await fetch(BASE() + "/integrations" + path, body === undefined ? {cache: "no-store"} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(d.error || `HTTP ${r.status}`); e.data = d; throw e; }
    return d;
  }
  const say = (kind, title, msg) => { if (typeof toast === "function") toast(kind, title, msg || ""); };
  let data = null, tab = "connected", review = null, busy = false, query = "";

  const panel = W.StrataSidebar.register({id: "integrations", icon: "⊕", title: "Integrations", mount(el) {
    el.innerHTML = `<div class="rt-int"><div class="rt-int__reload" hidden></div>
      <div class="rt-int__tabs" role="tablist">
        <button type="button" data-tab="connected">Connected</button><button type="button" data-tab="catalog">Catalog</button>
        <button type="button" data-tab="skills">Skills</button><button type="button" data-tab="custom">Your own</button></div>
      <div class="rt-int__body"></div></div>`;
    el.addEventListener("click", onClick);
    el.addEventListener("change", onChange);
    el.addEventListener("input", (e) => { if (e.target.matches(".rt-int__search")) { query = e.target.value.toLowerCase(); draw(true); searchMarket(); } });
  }, show: () => refresh()});

  async function refresh() {
    try { data = await api("/overview"); } catch (e) { data = {error: e.message}; }
    draw();
  }

  function pill(it) {
    if (!it.ready) return `<span class="rt-int__pill rt-int__pill--warn">Needs a key</span>`;
    if (it.enabled === false) return `<span class="rt-int__pill">Off</span>`;
    if (it.needs_reload) return `<span class="rt-int__pill rt-int__pill--wait">Waiting for reload</span>`;
    const lv = it.live;
    if (!lv) return `<span class="rt-int__pill">Not loaded</span>`;
    if (lv.status === "ready") return `<span class="rt-int__pill rt-int__pill--ok">Ready · ${lv.tools} tool${lv.tools === 1 ? "" : "s"}</span>`;
    if (lv.status === "failed") return `<span class="rt-int__pill rt-int__pill--bad" title="${E(lv.error)}">Did not start</span>`;
    return `<span class="rt-int__pill">${E(lv.status)}</span>`;
  }

  function draw(keepFocus) {
    const el = panel.el; if (!el) return;
    for (const b of el.querySelectorAll("[data-tab]")) b.setAttribute("aria-selected", String(b.dataset.tab === tab));
    const rl = el.querySelector(".rt-int__reload");
    rl.hidden = !(data && data.needs_reload);
    rl.innerHTML = `<span>Changes take effect when Qwen reloads its tools (about 30 s; the open chat is kept).</span>
      <button type="button" class="st-btn" data-act="reload">Reload now</button>`;
    const body = el.querySelector(".rt-int__body");
    if (!data) { body.innerHTML = `<div class="rt-sb__empty">Loading…</div>`; return; }
    if (data.error) { body.innerHTML = `<div class="rt-sb__empty">${E(data.error)}</div>`; return; }
    if (keepFocus && tab === "catalog") { body.querySelector(".rt-int__grid").innerHTML = catalogCards(); return; }
    body.innerHTML = review ? reviewCard() : tab === "connected" ? connected() : tab === "catalog" ? catalogTab() :
      tab === "skills" ? skillsTab() : customTab();
  }

  function connected() {
    const b = data.builtin || {};
    const base = [["🔎", "Web search (Exa)", b.exa], ["⌨", "Terminal", b.shell]].map(([i, n, lv]) => `<div class="rt-int__row">
      <span class="rt-int__ico">${i}</span><div class="rt-int__main"><b>${n}</b><small>Built in</small></div>
      ${lv && lv.status === "ready" ? `<span class="rt-int__pill rt-int__pill--ok">Ready · ${lv.tools} tools</span>` : `<span class="rt-int__pill">${E(lv ? lv.status : "not loaded")}</span>`}</div>`).join("");
    const mine = data.items.map((it) => `<div class="rt-int__row" data-id="${E(it.id)}">
      <span class="rt-int__ico">${E(it.icon || "🔌")}</span>
      <div class="rt-int__main"><b>${E(it.name)}</b><small>${E(it.about || "")}</small>
        ${it.last_test ? `<small class="rt-int__test">${it.last_test.ok ? `Last test: worked, ${it.last_test.tools} tools` : `Last test failed: ${E(it.last_test.error)}`}</small>` : ""}
        <div class="rt-int__acts">
          <button type="button" class="st-btn st-btn--ghost" data-act="test">Test</button>
          ${(it.secrets || []).length ? `<button type="button" class="st-btn st-btn--ghost" data-act="keys">Keys</button>` : ""}
          <button type="button" class="st-btn st-btn--ghost" data-act="remove">Remove</button></div>
        <div class="rt-int__keys" hidden>${keyInputs(it)}<button type="button" class="st-btn" data-act="savekeys">Save keys</button></div>
      </div>
      <div class="rt-int__side">${pill(it)}<label class="rt-int__sw" title="On / off"><input type="checkbox" data-act="toggle" ${it.enabled !== false ? "checked" : ""}><span></span></label></div>
    </div>`).join("");
    const sk = (data.skills || []).filter((s) => s.enabled).length;
    return base + (mine || `<div class="rt-sb__empty">No connectors yet. Open the <a href="#" data-goto="catalog">Catalog</a> to add one.</div>`) +
      `<div class="rt-int__note">Skills: ${sk} on${data.skills_live ? "" : data.skills && data.skills.length ? " (load with the next reload)" : ""}. <a href="#" data-goto="skills">Manage skills</a></div>`;
  }

  function keyInputs(it) {
    return (it.secrets || []).map((s) => `<label class="rt-int__field"><span>${E(s.label || s.key)}${s.optional ? " (optional)" : ""}
      ${s.help ? ` · <a href="${E(s.help)}" target="_blank" rel="noopener">get one</a>` : ""}</span>
      <input type="password" class="st-input" data-secret="${E(s.key)}" autocomplete="off" spellcheck="false"
        placeholder="${s.set ? `Saved (…${E(s.last4 || "")}). Type to replace` : "Paste it here"}"></label>`).join("");
  }

  function catalogCards() {
    const have = new Set(data.items.map((i) => i.id));
    return data.catalog.filter((c) => !query || (c.name + " " + c.about + " " + c.category).toLowerCase().includes(query)).map((c) => `
      <button type="button" class="rt-int__card" data-review="${E(c.id)}" ${have.has(c.id) ? "data-have" : ""}>
        <span class="rt-int__ico">${E(c.icon)}</span><b>${E(c.name)}</b><small>${E(c.about)}</small>
        <em>${have.has(c.id) ? "Added" : c.kind === "npx" && !data.node ? "Needs Node.js" : (c.secrets || []).some((s) => !s.optional) ? "Needs a key" : "No key needed"} · ${E(c.category)}</em></button>`).join("");
  }
  const catalogTab = () => `<input class="st-input rt-int__search" type="search" placeholder="Search thousands of connectors and skills" value="${E(query)}" spellcheck="false">
    <div class="rt-int__grid">${catalogCards()}</div><div class="rt-mk">${marketHtml()}</div>`;

  // ---- the open catalogs: skills.sh and the official MCP registry (market.py)
  let market = null, marketFor = "", marketTimer = null, picks = null, open = null;
  const many = (n) => n == null ? "" : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M installs` : n >= 1000 ? `${Math.round(n / 1000)}K installs` : `${n} installs`;
  const skillCard = (s) => `<button type="button" class="rt-int__card" data-mk-skill="${E(s.source)}" data-name="${E(s.skill)}"><span class="rt-int__ico">🧩</span><b>${E(s.name)}</b>
    <small>by ${E(s.publisher)}${s.known ? " ✓" : ""}</small><em>${E(many(s.installs) || "Skill")}</em></button>`;
  const serverCard = (s, i) => `<button type="button" class="rt-int__card" data-mk-server="${i}"><span class="rt-int__ico">🔌</span><b>${E(s.name)}</b><small>${E(s.about)}</small>
    <em>${E(s.publisher)}${s.known ? " ✓" : ""} · ${(s.secrets || []).some((x) => !x.optional) ? "Needs a key" : s.run.kind === "url" ? "Online" : "Runs on this PC"}</em></button>`;
  function marketHtml() {
    if (open) return open;
    const q = query.trim();
    if (q.length < 2) return picks ? `<h4>Good skills to start with</h4>` + picks.map((g) => `<div class="rt-int__note">${E(g.group)}</div><div class="rt-int__grid">${g.skills.map(skillCard).join("")}</div>`).join("") : "";
    if (!market || marketFor !== q) return `<div class="rt-sb__empty">Searching the catalogs…</div>`;
    return (market.problems || []).map((p) => `<div class="rt-int__note">${E(p)}</div>`).join("") +
      `<h4>Skills (${market.skills.length})</h4><div class="rt-int__grid">${market.skills.map(skillCard).join("") || "None found."}</div>` +
      `<h4>Connectors (${market.servers.length})</h4><div class="rt-int__grid">${market.servers.map(serverCard).join("") || "None found."}</div>` +
      `<div class="rt-int__note">From skills.sh and the official MCP registry. ✓ is a well-known publisher, or the maker of that service. Alter has not checked the others: read before you add.</div>`;
  }
  const drawMarket = () => { const m = panel.el && panel.el.querySelector(".rt-mk"); if (m) m.innerHTML = marketHtml(); };
  async function searchMarket() {
    clearTimeout(marketTimer); open = null; drawMarket();
    const q = query.trim(); if (q.length < 2) { if (!picks) try { picks = (await api("/picks")).picks; drawMarket(); } catch (e) {} return; }
    marketTimer = setTimeout(async () => {
      let r; try { r = await api("/search?q=" + encodeURIComponent(q)); } catch (e) { r = {skills: [], servers: [], problems: [e.message]}; }
      if (query.trim() === q) { market = r; marketFor = q; drawMarket(); }
    }, 300);
  }
  async function onMarket(t) {
    const sk = t.closest("[data-mk-skill]"), sv = t.closest("[data-mk-server]"), act = t.closest("[data-mk]");
    if (sk) {
      open = `<div class="rt-sb__empty">Reading the skill…</div>`; drawMarket();
      try {
        const s = await api(`/look?source=${encodeURIComponent(sk.dataset.mkSkill)}&skill=${encodeURIComponent(sk.dataset.name)}`);
        open = `<div class="rt-int__review"><button type="button" class="st-btn st-btn--ghost" data-mk="back">⬅ Back</button><h3>🧩 ${E(s.title)}</h3><p>${E(s.about)}</p>
          <div class="rt-int__facts"><b>Published by</b><p>${E(s.publisher)}${s.known ? " ✓" : " (not checked by Alter)"} · <a href="${E(s.url)}" target="_blank" rel="noopener">GitHub</a></p><b>Contains</b><p>${s.files.length} file(s)${
            s.scripts ? `, ${s.scripts} of them scripts. They only run if you approve a command.` : ", no scripts"}</p><b>Licence</b><p>${E(s.license)}${s.restricted ? " - all rights reserved: read it before you use this skill" : ""}</p></div>
          <details><summary>Read what it tells Qwen</summary><pre class="rt-int__skilltext">${E(s.text)}</pre></details>
          <button type="button" class="st-btn" data-mk="install" data-source="${E(s.source)}" data-name="${E(s.skill)}">Install</button></div>`;
      } catch (e) { open = `<div class="rt-int__review"><button type="button" class="st-btn st-btn--ghost" data-mk="back">⬅ Back</button><p>${E(e.message)}</p></div>`; }
      return drawMarket();
    }
    if (sv) {
      const s = market.servers[+sv.dataset.mkServer]; chosen = s;
      open = `<div class="rt-int__review"><button type="button" class="st-btn st-btn--ghost" data-mk="back">⬅ Back</button><h3>🔌 ${E(s.name)}</h3><p>${E(s.about)}</p>
        <div class="rt-int__facts"><b>Published by</b><p>${E(s.publisher)}${s.known ? " ✓" : " (not checked by Alter)"}${s.url ? ` · <a href="${E(s.url)}" target="_blank" rel="noopener">More about it</a>` : ""}</p>
          <b>Runs</b><p>${s.run.kind === "url" ? `On the internet at ${E(s.run.url)}. It gets whatever Qwen sends to its tools.` : `On this PC: ${E(s.run.args[1])}, downloaded from npm. It can do what any program you start can do.`}</p></div>
        ${keyInputs({secrets: (s.secrets || []).map((x) => ({...x, key: x.key.toUpperCase().replace(/[^A-Z0-9_]/g, "_"), set: false}))})}
        <button type="button" class="st-btn" data-mk="add">Add and test</button>${s.run.kind === "url" && !s.secrets.length ? ` <button type="button" class="st-btn st-btn--ghost" data-mk="signin">Add with a sign-in</button>
          <p class="rt-int__small">Choose the sign-in if this service needs your account: your browser opens its own sign-in page.</p>` : ""}</div>`;
      return drawMarket();
    }
    const a = act.dataset.mk;
    if (a === "back") { open = null; return drawMarket(); }
    act.disabled = true; act.textContent = a === "install" ? "Installing…" : "Adding…";
    try {
      if (a === "install") {
        const r = await api("/market/skill", {source: act.dataset.source, skill: act.dataset.name});
        say("ok", `${r.installed[0]} is installed`, "Qwen reads it when a task needs it."); open = null; return refresh();
      }
      const s = chosen, secrets = {};
      for (const i of panel.el.querySelectorAll(".rt-mk [data-secret]")) if (i.value.trim()) secrets[i.dataset.secret] = i.value.trim();
      const run = a === "signin" ? {kind: "command", command: "npx", args: ["-y", "mcp-remote", s.run.url]} : s.run;
      const r = await api("/add", {custom: {name: s.name.slice(0, 30), about: s.about, secrets: a === "signin" ? [] : s.secrets, ...run}, secrets});
      open = null; tab = "connected"; await refresh();
      if (a === "signin") say("ok", `${s.name} is added`, "Finish the sign-in in your browser, then press Reload now.");
      const x = await api("/test", {id: r.item.id}); await refresh();
      if (x.ok) say("ok", "It works", `${x.tools.length} tools found. Click Reload now to give them to Qwen.`);
      else say("warn", "Added, but the test failed", `${x.error}${/401|unauthor/i.test(x.error || "") && a !== "signin" ? " It needs your account: remove it and choose Add with a sign-in." : ""}`);
    } catch (e) { act.disabled = false; act.textContent = a === "install" ? "Install" : "Add and test"; say("warn", "That did not work", e.message); }
  }
  let chosen = null;

  function reviewCard() {
    const c = review;
    return `<div class="rt-int__review">
      <button type="button" class="st-btn st-btn--ghost" data-act="back">⬅ Back</button>
      <h3><span class="rt-int__ico">${E(c.icon)}</span>${E(c.name)}</h3><p>${E(c.about)}</p>
      <div class="rt-int__facts"><b>It can</b><ul>${(c.access || []).map((a) => `<li>${E(a)}</li>`).join("")}</ul>
        <b>It sends</b><p>${E(c.sends || "")}</p>
        <b>Runs</b><p>${c.kind === "url" ? `On the internet at ${E(c.url)}` : `On this PC (${E(c.package)}, downloaded from npm the first time)`}</p></div>
      ${c.tip ? `<p class="rt-int__tip">💡 ${E(c.tip)}</p>` : ""}
      ${(c.fields || []).map((f) => `<label class="rt-int__field"><span>${E(f.label)}</span>
        <textarea class="st-input" data-field="${E(f.key)}" rows="3" placeholder="${E(f.placeholder || "")}"></textarea></label>`).join("")}
      ${keyInputs({secrets: (c.secrets || []).map((s) => ({...s, set: false}))})}
      <p class="rt-int__small">Keys go to Windows Credential Manager, never into a file or to Qwen. Every command and file change Qwen makes still needs your approval.</p>
      <button type="button" class="st-btn" data-act="add" ${busy ? "disabled" : ""}>${busy ? "Adding and testing…" : "Add and test"}</button>
      <div class="rt-int__result"></div></div>`;
  }

  // ------------------------------------------------------------------ actions
  async function onClick(e) {
    const t = e.target;
    const go = t.closest("[data-goto]"); if (go) { e.preventDefault(); tab = go.dataset.goto; review = null; open = null; draw(); if (tab === "catalog") searchMarket(); return; }
    const tb = t.closest("[data-tab]"); if (tb) { tab = tb.dataset.tab; review = null; open = null; draw(); if (tab === "catalog") searchMarket(); return; }
    if (t.closest(".rt-mk button")) return onMarket(t);
    const rv = t.closest("[data-review]");
    if (rv) { if (rv.hasAttribute("data-have")) { tab = "connected"; return draw(); } review = data.catalog.find((c) => c.id === rv.dataset.review); return draw(); }
    const a = t.closest("[data-act]"); if (!a || a.matches("input")) return;
    const act = a.dataset.act, row = a.closest("[data-id]"), id = row && row.dataset.id;
    try {
      if (act === "back") { review = null; return draw(); }
      if (act === "reload") return reload(false);
      if (act === "keys") { const k = row.querySelector(".rt-int__keys"); k.hidden = !k.hidden; return; }
      if (act === "savekeys") {
        for (const i of row.querySelectorAll("[data-secret]")) if (i.value.trim()) await api("/secret", {id, key: i.dataset.secret, value: i.value});
        say("ok", "Keys saved", "Kept in Windows Credential Manager."); return refresh();
      }
      if (act === "test") return test(id, row);
      if (act === "remove") {
        if (!confirm("Remove this integration and delete its saved keys?")) return;
        await api("/remove", {id}); say("ok", "Removed", "It leaves Qwen's tools at the next reload."); return refresh();
      }
      if (act === "add") return add(a.closest(".rt-int__review"));
      if (W.StrataIntegrationsExtra && W.StrataIntegrationsExtra[act]) return W.StrataIntegrationsExtra[act](a, {api, refresh, say, panel});
    } catch (err) { say("warn", "Integrations", err.message); }
  }
  async function onChange(e) {
    const t = e.target;
    if (t.dataset.act === "toggle") {
      const id = t.closest("[data-id]").dataset.id;
      try { await api("/toggle", {id, enabled: t.checked}); refresh(); } catch (err) { say("warn", "Integrations", err.message); }
    }
    if (W.StrataIntegrationsExtra && W.StrataIntegrationsExtra.change) W.StrataIntegrationsExtra.change(e, {api, refresh, say, panel});
  }
  async function test(id, row) {
    const pl = row.querySelector(".rt-int__pill"); if (pl) pl.textContent = "Testing…";
    const r = await api("/test", {id});
    if (r.ok) say("ok", "It works", `${r.tools.length} tools: ${r.tools.slice(0, 6).map((x) => x.name).join(", ")}${r.tools.length > 6 ? ", …" : ""}`);
    else say("warn", "The test failed", r.error);
    refresh();
  }
  async function add(card) {
    const c = review, values = {}, secrets = {};
    for (const f of card.querySelectorAll("[data-field]")) values[f.dataset.field] = f.value;
    for (const s of card.querySelectorAll("[data-secret]")) if (s.value.trim()) secrets[s.dataset.secret] = s.value.trim();
    const missing = (c.secrets || []).filter((s) => !s.optional && !secrets[s.key]);
    if (missing.length) return say("warn", "A key is needed", missing.map((s) => s.label).join(", "));
    busy = true; draw();
    const out = card.isConnected ? null : null;
    try {
      await api("/add", {id: c.id, values, secrets});
      const r = await api("/test", {id: c.id});
      busy = false; review = null; tab = "connected"; await refresh();
      if (r.ok) say("ok", `${c.name} is added`, `${r.tools.length} tools found. Click Reload now to give them to Qwen.`);
      else say("warn", `${c.name} is added, but the test failed`, r.error);
    } catch (err) { busy = false; draw(); say("warn", "Could not add it", err.message); }
    return out;
  }
  async function reload(force) {
    try {
      const r = await api("/reload", {force});
      say("ok", "Reloading", r.message);
      setTimeout(refresh, 35000); setTimeout(refresh, 70000);
    } catch (err) {
      if (err.data && err.data.busy) { if (confirm(err.message + "\n\nReload anyway? The current answer stops.")) return reload(true); return; }
      say("warn", "Could not reload", err.message);
    }
  }
  W.StrataIntegrations = {refresh, draw: () => draw(), set: (k, v) => { if (k === "tab") tab = v; }, get data() { return data; }};

  // tabs that live in the second half of this file
  let skillsTab = () => "", customTab = () => "";
  W.StrataIntegrations._setTabs = (s, c) => { skillsTab = s; customTab = c; };
})(window);

// ---------------------------------------------------------------------- Skills and Your own tabs
(function (W) {
  const I = W.StrataIntegrations; if (!I) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const skillsTab = () => {
    const sk = (I.data && I.data.skills) || [];
    return `<div class="rt-int__note">A skill is a folder of instructions (a <code>SKILL.md</code>) for one kind of task. Qwen sees one line per
      skill and reads the rest only when a task needs it, so skills cost almost nothing until used.</div>
    ${sk.map((s) => `<div class="rt-int__row" data-skill="${E(s.name)}"><span class="rt-int__ico">🧩</span>
      <div class="rt-int__main"><b>${E(s.title)}</b><small>${E(s.description)}</small>
        <small class="rt-int__test">${s.files} file${s.files === 1 ? "" : "s"}${s.scripts ? ` · ${s.scripts} script${s.scripts === 1 ? "" : "s"} (they run only if you approve each command)` : ""}${s.source ? ` · from ${E(s.source)}` : ""}</small>
        <div class="rt-int__acts"><button type="button" class="st-btn st-btn--ghost" data-act="skillview">View</button>
          <button type="button" class="st-btn st-btn--ghost" data-act="skillremove">Remove</button></div>
        <pre class="rt-int__skilltext" hidden></pre></div>
      <div class="rt-int__side"><label class="rt-int__sw"><input type="checkbox" data-skilltoggle ${s.enabled ? "checked" : ""}><span></span></label></div></div>`).join("") ||
      `<div class="rt-sb__empty">No skills yet.</div>`}
    <h4>Install a skill</h4>
    <label class="rt-int__field"><span>From GitHub (a repository, or a folder with a SKILL.md)</span>
      <input class="st-input" data-skillurl placeholder="https://github.com/owner/repo/tree/main/skills/name" spellcheck="false"></label>
    <div class="rt-int__acts"><button type="button" class="st-btn" data-act="skillurl">Install</button>
      <label class="st-btn st-btn--ghost rt-int__upload">Upload a .zip<input type="file" accept=".zip" data-skillzip hidden></label></div>
    <details class="rt-int__write"><summary>Write your own</summary>
      <label class="rt-int__field"><span>Name</span><input class="st-input" data-skname placeholder="release-notes" spellcheck="false"></label>
      <label class="rt-int__field"><span>When to use it (one line; Qwen decides from this)</span><input class="st-input" data-skdesc placeholder="Write release notes from a git log in our house style"></label>
      <label class="rt-int__field"><span>Instructions</span><textarea class="st-input" data-sktext rows="8" placeholder="1. Group changes into Added / Changed / Fixed…"></textarea></label>
      <button type="button" class="st-btn" data-act="skillwrite">Save skill</button></details>`;
  };
  const customTab = () => `<div class="rt-int__note">Any MCP server: an address (it must speak Streamable HTTP, usually ending in /mcp)
    or a command that starts one on this PC. Check what it does before adding it: its tools act with your keys.</div>
    <label class="rt-int__field"><span>Name</span><input class="st-input" data-cname placeholder="my-server" spellcheck="false"></label>
    <div class="rt-int__acts rt-int__kind"><label><input type="radio" name="rt-int-kind" value="url" checked> Address</label>
      <label><input type="radio" name="rt-int-kind" value="command"> Command on this PC</label></div>
    <label class="rt-int__field" data-for="url"><span>Address</span><input class="st-input" data-curl placeholder="https://example.com/mcp" spellcheck="false"></label>
    <label class="rt-int__field" data-for="command" hidden><span>Command</span><input class="st-input" data-ccmd placeholder="npx -y @scope/some-mcp-server --flag" spellcheck="false"></label>
    <label class="rt-int__field"><span>Key name (optional, e.g. API_KEY)</span><input class="st-input" data-ckey spellcheck="false"></label>
    <label class="rt-int__field"><span>Key value</span><input type="password" class="st-input" data-cval autocomplete="off"></label>
    <p class="rt-int__small">For an address the key is sent as <code>Authorization: Bearer …</code>; for a command it is given as an environment variable with the key's name.</p>
    <button type="button" class="st-btn" data-act="customadd">Add and test</button>`;
  I._setTabs(skillsTab, customTab);

  const fileB64 = (f) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(f); });
  W.StrataIntegrationsExtra = {
    async skillurl(a, {api, refresh, say, panel}) {
      const url = panel.el.querySelector("[data-skillurl]").value.trim(); if (!url) return;
      a.disabled = true; a.textContent = "Installing…";
      try { const r = await api("/skill/install", {url}); say("ok", "Skill installed", r.installed.join(", ") + ". It is available after Reload now."); }
      catch (e) { say("warn", "Could not install it", e.message); }
      refresh();
    },
    async skillwrite(a, {api, refresh, say, panel}) {
      const q = (s) => panel.el.querySelector(s).value.trim();
      if (!q("[data-skname]") || !q("[data-sktext]")) return say("warn", "Skill", "Give it a name and instructions.");
      try { const r = await api("/skill/install", {name: q("[data-skname]"), description: q("[data-skdesc]"), text: q("[data-sktext]")});
        say("ok", "Skill saved", r.installed.join(", ")); } catch (e) { say("warn", "Could not save it", e.message); }
      refresh();
    },
    async skillview(a, {api}) {
      const row = a.closest("[data-skill]"), pre = row.querySelector(".rt-int__skilltext");
      if (!pre.hidden) { pre.hidden = true; return; }
      const d = await api(`/skill?name=${encodeURIComponent(row.dataset.skill)}`);
      pre.textContent = d.text; pre.hidden = false;
    },
    async skillremove(a, {api, refresh, say}) {
      const n = a.closest("[data-skill]").dataset.skill;
      if (!confirm(`Delete the skill "${n}" from this PC?`)) return;
      await api("/skill/remove", {name: n}); say("ok", "Skill removed", n); refresh();
    },
    async customadd(a, {api, refresh, say, panel}) {
      const q = (s) => (panel.el.querySelector(s) || {}).value || "";
      const kind = panel.el.querySelector('input[name="rt-int-kind"]:checked').value;
      const cmd = q("[data-ccmd]").trim().match(/"[^"]*"|\S+/g) || [];
      const custom = {name: q("[data-cname]").trim(), kind, url: q("[data-curl]").trim(),
        command: cmd[0] ? cmd[0].replace(/"/g, "") : "", args: cmd.slice(1).map((x) => x.replace(/"/g, "")),
        secrets: q("[data-ckey]").trim() ? [{key: q("[data-ckey]").trim()}] : []};
      const secrets = {}; if (custom.secrets.length && q("[data-cval]").trim()) secrets[custom.secrets[0].key.toUpperCase().replace(/[^A-Z0-9_]/g, "_")] = q("[data-cval]").trim();
      a.disabled = true; a.textContent = "Adding and testing…";
      try {
        const r = await api("/add", {custom, secrets}), t = await api("/test", {id: r.item.id});
        if (t.ok) say("ok", `${r.item.name} is added`, `${t.tools.length} tools found. Click Reload now to give them to Qwen.`);
        else say("warn", `${r.item.name} is added, but the test failed`, t.error);
        I.set("tab", "connected");
      } catch (e) { say("warn", "Could not add it", e.message); }
      a.disabled = false; a.textContent = "Add and test"; refresh();
    },
    async change(e, {api, refresh, say, panel}) {
      const t = e.target;
      if (t.name === "rt-int-kind") {
        for (const f of panel.el.querySelectorAll("[data-for]")) f.hidden = f.dataset.for !== t.value;
      } else if (t.matches("[data-skilltoggle]")) {
        await api("/skill/toggle", {name: t.closest("[data-skill]").dataset.skill, enabled: t.checked}); refresh();
      } else if (t.matches("[data-skillzip]") && t.files[0]) {
        const f = t.files[0];
        if (f.size > 25 * 1024 * 1024) return say("warn", "Too big", "The zip must be under 25 MB.");
        try { const r = await api("/skill/install", {zip_b64: await fileB64(f), filename: f.name}); say("ok", "Skill installed", r.installed.join(", ")); }
        catch (err) { say("warn", "Could not install it", err.message); }
        refresh();
      }
    },
  };
})(window);
