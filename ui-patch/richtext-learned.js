// richtext-learned.js - the Lessons panel (local add-on), and the few lessons that fit go along with each message. The store is learned.py on this PC.
"use strict";
(function (W) {
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const say = (kind, msg) => { if (typeof toast === "function") toast(kind, "Lessons", msg || ""); };
  async function api(path, body, signal) {
    const r = await fetch(W.StrataHostBase + "/lessons" + path, body === undefined ? {cache: "no-store", signal} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), signal});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  // ---- with a message: looked up once, kept with that message, so the conversation before it never changes (the model's memory of it stays valid)
  if (typeof generateReply === "function" && typeof apiMessages === "function" && typeof messages !== "undefined") {
    const reply = generateReply, build = apiMessages;
    W.generateReply = async function () {
      const m = [...messages].reverse().find((x) => x.role === "user");
      if (m && m.lessons === undefined) {
        const stop = new AbortController(), t = setTimeout(() => stop.abort(), 400);              // never holds a message up
        try { m.lessons = (await api("/for", {text: m.text || "", chat: typeof chatId !== "undefined" && chatId ? String(chatId) : ""}, stop.signal)).text || ""; } catch (e) { m.lessons = ""; } finally { clearTimeout(t); }
      }
      return reply.apply(this, arguments);
    };
    W.apiMessages = function () {
      const out = build.apply(this, arguments), text = (c) => typeof c === "string" ? c : Array.isArray(c) ? (c.find((p) => p.type === "text") || {}).text || "" : "";
      let i = 0;
      for (const m of messages) {
        if (m.role !== "user") continue;
        while (i < out.length && !(out[i].role === "user" && text(out[i].content).startsWith((m.text || "").trim().slice(0, 40)))) i++;
        if (i >= out.length) break;
        if (m.lessons) { const c = out[i].content; out[i] = {...out[i], content: typeof c === "string" ? c + m.lessons : c.map((p) => p.type === "text" ? {...p, text: p.text + m.lessons} : p)}; }
        i++;
      }
      return out;
    };
  }
  if (!W.StrataSidebar) return;
  document.addEventListener("click", (e) => { if (e.target.closest && e.target.closest("[data-open-lessons]")) W.StrataSidebar.show("lessons"); });
  const NAMES = {suggested: "Suggested", active: "In use", paused: "Paused", retired: "Retired"};
  const AREA = {all: "every answer", chat: "chat", browser: "websites", apps: "apps", files: "files", settings: "settings", brief: "brief", prices: "prices", reports: "reports", code: "code"};
  let state = "", area = "", text = "", next = "", timer = null, editing = "", typing = null, turn = 0;
  const panel = W.StrataSidebar.register({id: "lessons", icon: "💡", title: "Lessons", mount(el) {
    el.innerHTML = `<div class="rt-le">
      <div class="rt-le__toolbar">
        <div class="rt-le__row">
          <button type="button" class="rt-f__btn" data-le="review">Look back now</button>
          <small data-le-now role="status"></small>
        </div>
        <details class="rt-le__settings"><summary>Learning settings</summary>
          <p class="muted small">Alter reviews conversations on this PC. It uses a new lesson after you approve it, or after a repeat and a successful test.</p>
          <div class="rt-le__row"><label><input type="checkbox" data-le-set="learn"> Learn from my conversations</label>
          <label><input type="checkbox" data-le-set="use"> Use lessons</label></div>
        </details>
      </div>
      <div class="rt-le__filters">
        <input class="st-input" type="search" data-le-text placeholder="Search lessons" aria-label="Search lessons">
        <select class="rt-f__sel" data-le-area aria-label="Lesson scope"><option value="">All scopes</option>${Object.entries(AREA).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
      </div>
      <div class="rt-le__row rt-le__tabs" data-le-tabs role="group" aria-label="Lesson status"></div>
      <div data-le-list></div><button type="button" class="rt-f__btn" data-le="more" hidden>Show more</button>
      <details class="rt-le__add"><summary>Add a lesson yourself</summary><textarea class="st-input" rows="2" maxlength="400" data-le-new placeholder="Answer in short sentences and give the result first."></textarea><button type="button" class="rt-f__btn" data-le="add">Add</button></details></div>`;
    el.addEventListener("click", onClick);
    el.addEventListener("input", (e) => { if (e.target.matches("[data-le-text]")) { clearTimeout(typing); typing = setTimeout(() => { text = e.target.value; load(); }, 200); } });
    el.addEventListener("change", async (e) => { const t = e.target;
      if (t.matches("[data-le-area]")) { area = t.value; load(); }
      if (t.dataset.leSet) try { status(await api("/settings", {[t.dataset.leSet]: t.checked})); } catch (x) { say("warn", x.message); } });
  }, show() { load(); }});
  const $ = (s) => panel.el.querySelector(s);
  const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, {day: "numeric", month: "short", year: "2-digit"});
  function row(l) {
    const id = E(l.id);
    if (editing === l.id) return `<li class="rt-le__one" data-state="${E(l.state)}">
      <label>Rule<textarea class="st-input" rows="3" maxlength="400" data-le-rule>${E(l.rule)}</textarea></label>
      <label>When it applies<input class="st-input" maxlength="300" data-le-cond value="${E(l.cond)}"></label>
      <div class="rt-le__row"><button type="button" class="rt-f__btn rt-f__btn--main" data-le="save" data-id="${id}">Save</button>
    <button type="button" class="rt-f__btn" data-le="cancel" data-id="${id}">Cancel</button></div></li>`;
    const origin = l.title && l.source === "a conversation" ? ` “${l.title.slice(0, 50)}”` : "";
    const evidence = [l.seen > 1 && `Came up ${l.seen}×`, l.uses && `Used ${l.uses}×`, l.repeats && `Repeated after use ${l.repeats}×`]
      .filter(Boolean).join(" · ");
    return `<li class="rt-le__one" data-row="${id}" data-state="${E(l.state)}">
      <div class="rt-le__meta"><span class="rt-le__status">${NAMES[l.state] || "Lesson"}</span><small>${E(AREA[l.area] || l.area)}</small></div>
      <p class="rt-le__rule">${E(l.rule)}</p>
      ${l.cond ? `<p class="rt-le__when"><b>When</b> ${E(l.cond)}</p>` : ""}
      <div class="rt-le__foot">
        ${l.state !== "active" ? `<button type="button" class="rt-f__btn rt-f__btn--main" data-le="use" data-id="${id}">${l.state === "paused" ? "Resume lesson" : "Use lesson"}</button>` : ""}
        <details data-le-details="${id}">
          <summary>Lesson details</summary>
          <small>From ${E((l.source || "earlier activity") + origin)} · ${day(l.created)}</small>
          ${evidence ? `<small>${E(evidence)}</small>` : ""}
          ${l.why ? `<p>${E(l.why)}</p>` : ""}
        </details>
        <details class="rt-le__menu">
          <summary>Actions</summary>
          <div class="rt-le__row">
            <button type="button" class="rt-f__btn" data-le="edit" data-id="${id}">Edit</button>
            ${l.state === "active" ? `<button type="button" class="rt-f__btn" data-le="pause" data-id="${id}">Pause</button>` : ""}
            <button type="button" class="rt-f__btn rt-le__delete" data-le="delete" data-id="${id}">Delete</button>
          </div>
        </details>
      </div>
    </li>`;
  }
  let rows = [];
  function status(d) {
    for (const k of ["learn", "use"]) $(`[data-le-set="${k}"]`).checked = d[k];
    $("[data-le-now]").textContent = d.now ? d.now + "…" : d.waiting ? `${d.waiting} to look back at, when the model is free` : "Nothing waiting";
    const all = Object.values(d.counts).reduce((a, b) => a + b, 0), n = (x) => Number(x || 0).toLocaleString();
    $("[data-le-tabs]").innerHTML = [["", "All", all], ...Object.entries(NAMES).map(([k, v]) => [k, v, d.counts[k]])].map(([k, v, c]) => `<button type="button" class="rt-le__tab" data-le="tab" data-state="${k}" aria-pressed="${k === state}">${v} <span>${n(c)}</span></button>`).join("");
    W.StrataSidebar.badge("lessons", d.counts.suggested || 0);
    clearTimeout(timer); if (W.StrataSidebar.isOpen("lessons")) timer = setTimeout(tick, d.now ? 3000 : 20000);
  }
  let was = "";
  async function tick() { try { const d = await api("/state"), k = JSON.stringify(d.counts); status(d); if (k !== was && !editing) load(); was = k; } catch (e) { timer = setTimeout(tick, 15000); } }
  function draw() {
    const list = $("[data-le-list]");
    const expanded = new Set([...list.querySelectorAll("[data-le-details][open]")].map((item) => item.dataset.leDetails));
    list.innerHTML = rows.length ? `<ul class="rt-le__list">${rows.map(row).join("")}</ul>` : `<div class="rt-f__note">${text ? "Nothing found." : "No lessons here yet."}</div>`;
    for (const detail of list.querySelectorAll("[data-le-details]")) detail.open = expanded.has(detail.dataset.leDetails);
    $('[data-le="more"]').hidden = !next;
  }
  async function load(more) {
    const mine = ++turn;
    try {
      const d = await api("/list?" + new URLSearchParams({state, area, text, after: more ? next : ""})); if (mine !== turn) return;
      rows = more ? [...rows, ...d.rows] : d.rows; next = d.more; was = JSON.stringify(d.counts); status(d); draw();
    } catch (e) { if (mine === turn) $("[data-le-list]").innerHTML = `<div class="rt-f__note">${E(e.message)}</div>`; }
  }
  async function onClick(e) {
    const b = e.target.closest("[data-le]"); if (!b) return; const what = b.dataset.le, id = b.dataset.id;
    try {
      if (what === "tab") { state = b.dataset.state; editing = ""; return load(); }
      if (what === "more") return load(true);
      if (what === "edit") { editing = id; draw(); $("[data-le-rule]")?.focus(); return; }
      if (what === "cancel") { editing = ""; draw(); $("[data-row=" + CSS.escape(id) + "] .rt-le__menu summary")?.focus(); return; }
      if (what === "review") { status(await api("/review", {})); return setTimeout(tick, 1500); }
      if (what === "add") { const t = $("[data-le-new]"); if (!t.value.trim()) return; await api("/change", {do: "add", rule: t.value}); t.value = ""; return load(); }
      if (what === "delete" && !W.confirm("Delete this lesson? It cannot be brought back.")) return;
      await api("/change", what === "save" ? {do: "edit", id, rule: $("[data-le-rule]").value, cond: $("[data-le-cond]").value} : {do: what, id}); editing = ""; load();
    } catch (err) { say("warn", err.message); }
  }
  api("/state").then((d) => W.StrataSidebar.badge("lessons", d.counts.suggested || 0)).catch(() => {});
})(window);
