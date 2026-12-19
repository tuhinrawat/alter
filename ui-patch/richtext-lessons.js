// richtext-lessons.js - the Instructions panel of the right sidebar (local add-on): the open project's rules file
// (STRATA.md / CLAUDE.md / AGENTS.md), the lessons learned from frontier corrections (active ones go into Qwen's
// instructions for this project), and the always-allow command list. Also adds a "Measurements" section to the Frontier panel.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  async function api(path, body) {
    const r = await fetch(BASE + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const say = (k, t, x) => (typeof toast === "function" ? toast(k, t, x, 6000) : alert(t + "\n" + x));
  const proj = () => W.StrataCode && W.StrataCode.project && W.StrataCode.project();

  const pane = W.StrataSidebar.register({id: "instructions", icon: "✎", title: "Instructions", mount(el) {
    el.innerHTML = `<div data-l="body"></div>`;
    el.addEventListener("click", onClick);
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("[data-l-new]")) { e.preventDefault(); add(); } });
  }, show: () => load()});

  async function load() {
    const p = proj();
    const box = pane.el.querySelector('[data-l="body"]');
    if (!p) { box.innerHTML = `<div class="rt-sb__empty">Open a project in Code mode to see its rules, lessons and allowed commands.</div>`; return; }
    let d;
    try { d = await api("/agent/lessons?project=" + encodeURIComponent(p.root)); } catch (e) { box.innerHTML = `<div class="rt-sb__empty">${E(e.message)}</div>`; return; }
    const act = d.lessons.filter((l) => l.active), cand = d.lessons.filter((l) => !l.active);
    const row = (l) => `<div class="rt-lesson${l.active ? "" : " rt-lesson--cand"}"><div class="rt-lesson__text">${E(l.text)}</div>
      <div class="rt-lesson__meta">${l.active ? "active" : "candidate"} · seen ${l.count}× · ${E((l.sources || []).slice(-1)[0] || "")}
        <span class="rt-lesson__btns">${l.active ? `<button type="button" data-l-act="deactivate" data-id="${E(l.id)}">Pause</button>` : `<button type="button" data-l-act="activate" data-id="${E(l.id)}">Use it</button>`}
        <button type="button" data-l-act="delete" data-id="${E(l.id)}">Delete</button></span></div></div>`;
    box.innerHTML = `<div class="rt-sb__sec">Project rules file</div>
      ${d.instructions.file ? `<div class="rt-sbrow"><span class="rt-sbrow__main"><b class="rt-mono">${E(d.instructions.file)}</b><span>Qwen reads it at the start of every step</span></span></div>
        <pre class="rt-f__pre">${E(d.instructions.preview)}</pre>` : `<div class="rt-sb__empty">No STRATA.md, CLAUDE.md or AGENTS.md in this project. Create one in the project root to give Qwen standing rules.</div>`}
      <div class="rt-sb__sec">Lessons in use · ${act.length}</div>
      ${act.length ? act.map(row).join("") : `<div class="rt-sb__empty">None yet. When a frontier check finds a mistake and Qwen fixes it, the rule behind it becomes a candidate; when the same kind of mistake comes back, or you click Apply fix, it is used from then on.</div>`}
      <div class="rt-f__keyrow"><input class="st-input" data-l-new placeholder="Add your own rule for Qwen in this project" spellcheck="true"><button type="button" class="rt-f__btn" data-l-add>Add</button></div>
      ${cand.length ? `<div class="rt-sb__sec">Candidates · ${cand.length}</div>` + cand.map(row).join("") : ""}
      <div class="rt-sb__sec">Always allowed commands · ${d.allowed.length}</div>
      ${d.allowed.length ? d.allowed.map((c, k) => `<div class="rt-sbrow"><span class="rt-sbrow__main"><b class="rt-mono">${E(c)}</b></span><button type="button" class="rt-f__btn" data-allow-remove="${k}">Remove</button></div>`).join("")
        : `<div class="rt-sb__empty">None. Use "Always allow" on a command's approval to add one.</div>`}`;
    pane.el.dataset.allowed = JSON.stringify(d.allowed);
    W.StrataSidebar.badge("instructions", 0);
    W.StrataSidebar.sub(`${act.length} lesson(s) in use`);
  }
  async function add() {
    const inp = pane.el.querySelector("[data-l-new]"), text = inp.value.trim();
    if (!text) return;
    try { await api("/agent/lessons", {project: proj().root, action: "add", text}); inp.value = ""; load(); } catch (e) { say("warn", "Could not add it", e.message); }
  }
  async function onClick(e) {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.hasAttribute("data-l-add")) return add();
    if (t.dataset.lAct) {
      if (t.dataset.lAct === "delete" && !confirm("Delete this lesson?")) return;
      try { await api("/agent/lessons", {project: proj().root, action: t.dataset.lAct, id: t.dataset.id}); load(); } catch (err) { say("warn", "Could not change it", err.message); }
    }
    if (t.dataset.allowRemove != null) {
      const list = JSON.parse(pane.el.dataset.allowed || "[]");
      list.splice(+t.dataset.allowRemove, 1);
      try { await api("/agent/allowlist", {project: proj().root, allowed: list}); load(); } catch (err) { say("warn", "Could not remove it", err.message); }
    }
  }

  // ------------------------------------------------------------------ Measurements, inside the Frontier panel
  const pct = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
  const money = (v) => (v == null ? "–" : v < 0.01 && v > 0 ? "$" + v.toFixed(4) : "$" + v.toFixed(2));
  async function drawMetrics() {
    const fp = document.querySelector('.rt-sb__pane[data-pane="frontier"] [data-f="metrics"]');   // the Overview tab only
    if (!fp || fp.querySelector("[data-metrics]")) return;
    const box = document.createElement("div");
    box.dataset.metrics = "1";
    box.className = "rt-ft__card";
    fp.append(box);
    try {
      const m = await api("/agent/metrics?days=30");
      box.innerHTML = `<div class="rt-ft__h">Your work, last 30 days <span class="rt-ft__muted">evaluations left out</span></div>
        <div class="rt-mgrid">
          <div><b>${m.runs}</b><span>Code mode runs</span></div>
          <div><b>${pct(m.escalation_rate)}</b><span>needed the frontier model</span></div>
          <div><b>${money(m.cost)}</b><span>spent</span></div>
          <div><b>${money(m.cost_per_code_run)}</b><span>per run that changed code</span></div>
          <div><b>${pct(m.first_try_pass)}</b><span>final checks passed first time (${m.checks})</span></div>
          <div><b>${m.issues_per_check ?? "–"}</b><span>real issues found per check</span></div>
        </div>
        ${Object.keys(m.decisions).length ? `<div class="rt-f__note">${Object.entries(m.decisions).map(([k, v]) => `${E(k)}: ${v.fired} asked, ${v.skipped} skipped`).join(" · ")}</div>` : ""}
        ${m.weeks.length > 1 ? `<div class="rt-f__note">By week (runs that needed it): ${m.weeks.map((w) => `${E(w.week.slice(5))} ${w.runs ? Math.round(100 * w.escalated / w.runs) : 0}%`).join(" · ")} - falling means Qwen is learning.</div>` : ""}`;
    } catch (e) { box.innerHTML = ""; }
  }
  setInterval(() => { if (W.StrataSidebar.isOpen("frontier")) drawMetrics(); }, 1500);
  W.addEventListener("strata:mode", () => { if (W.StrataSidebar.isOpen("instructions")) load(); });
})(window);
