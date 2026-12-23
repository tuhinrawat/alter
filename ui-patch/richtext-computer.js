// richtext-computer.js - the Computer panel (local add-on): the local model works your Windows apps.
// You write a goal, and pick a window or let the model choose; it asks before it opens an app or uses another window. Every change shows up on the approval card above the message box first.
// Terminals, browsers, File Explorer, Windows settings, password managers and Claude are never offered or touched.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const say = (kind, title, msg) => { if (typeof toast === "function") toast(kind, title, msg || ""); };
  async function api(path, body) {
    const r = await fetch(W.StrataHostBase + "/computer" + path, body === undefined ? {cache: "no-store"} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  let wins = null, timer = null, drawn = "";
  const panel = W.StrataSidebar.register({id: "computer", icon: "🖱", title: "Computer", mount(el) {
    el.innerHTML = `<div class="rt-pc">
      <div class="rt-f__note">Qwen works your apps through their buttons and fields. Your mouse does not move. You approve every app it opens or uses, and every change.</div>
      <label class="rt-f__lab" for="rt-pc-win">Start in</label>
      <div class="rt-f__keyrow"><select class="rt-f__sel" id="rt-pc-win"></select><button type="button" class="rt-f__btn" data-pc="windows">Refresh</button></div>
      <label class="rt-f__lab" for="rt-pc-goal">What should be done</label>
      <textarea class="st-input" id="rt-pc-goal" rows="3" maxlength="2000" placeholder="Work out 48 x 17 in Calculator and put the result in a new note."></textarea>
      <div class="rt-pv__acts"><button type="button" class="rt-f__btn rt-f__btn--main" data-pc="start">Start</button>
        <button type="button" class="rt-f__btn rt-pc__stop" data-pc="stop" hidden>Stop now</button></div>
      <div data-pc-out></div><div class="rt-f__note" data-pc-blocked></div>
      <details class="rt-ac" data-ac><summary>Accounts <span data-ac-n></span></summary><div data-ac-body></div></details></div>`;
    el.querySelector("[data-ac]").addEventListener("toggle", (e) => { if (e.target.open) accounts(); });
    el.addEventListener("input", (e) => { if (e.target.matches("[data-ac-find]")) drawFound(); });
    el.addEventListener("change", onAllow);
    el.addEventListener("submit", onPassword);
    el.addEventListener("click", onClick);
  }, show() { windows(); poll(); accounts(); }});
  const $ = (s) => panel.el.querySelector(s);

  async function windows() {
    try { wins = await api("/windows"); } catch (e) { $("[data-pc-blocked]").textContent = e.message; return; }
    const sel = $("#rt-pc-win"), keep = sel.value;
    sel.innerHTML = `<option value="0">Let Qwen choose an app (it asks first)</option><option value="browser">Alter's browser (websites)</option>` + wins.windows.map((w) => `<option value="${w.hwnd}">${E(w.app)} - ${E(w.title)}</option>`).join("");
    if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
    $("[data-pc-blocked]").textContent = wins.blocked.length ? `Open but never used: ${wins.blocked.join(", ")}` : "";
  }
  const DID = {press: ["Pressed", "Not pressed:"], set_text: ["Typed into", "Not typed into"], set_number: ["Set", "Not set:"],
               choose: ["Chose in", "Not chosen in"], open: ["Opened", "Not opened:"], close: ["Closed", "Not closed:"], open_app: ["Opened", "Not opened:"], click: ["Clicked", "Not clicked:"], click_seen: ["Clicked by sight:", "Not clicked:"], see: ["Looked at the picture:", "Not seen:"], prices: ["Looked up prices:", "Prices not looked up:"], type: ["Typed into", "Not typed into"], sign_in: ["Signed in to", "Not signed in to"], use: ["Using", "Not used:"]};
  const stepHtml = (s) => { const w = DID[s.action] || [s.action, s.action];
    return `<li><b>${E(/^not known/.test(s.result) ? "Unclear:" : w[/^(declined|refused|not run)/.test(s.result) ? 1 : 0])}</b> ${E(s.control)}${s.text != null ? `${s.action === "use" ? " in " + E(s.text) : `: “${E(s.text)}”`}` : ""}
    <small>${s.app && !/^(use|open_app)$/.test(s.action) ? E(s.app) + " · " : ""}${E(s.result)}</small></li>`; };
  const MARK = {met: ["ok", "✓", "Shown by the app"], "not met": ["bad", "✗", "Not right"], "not shown": ["dim", "?", "Could not be checked"]};
  const partHtml = (p) => { const m = MARK[p.state] || MARK["not shown"];
    return `<li class="rt-pc__part--${m[0]}"><b title="${m[2]}" aria-label="${m[2]}">${m[1]}</b><div>${E(p.need)}${p.why ? `<small>${E(p.why)}</small>` : ""}${
      (p.proof || []).length ? `<details><summary>Evidence</summary>${p.proof.map((x) => `<code>${E(x)}</code>`).join("")}</details>` : ""}</div></li>`; };
  function sourceLink(address) {
    try {
      const url = new URL(address);
      if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) {
        return `<a href="${E(url.href)}" target="_blank" rel="noopener noreferrer">${E(address)}</a>`;
      }
    } catch (err) {}
    return E(address);
  }
  function sourceCards(sources, read) {
    if (!sources.length) return "";
    return `<details class="rt-pc__sources"${sources.length > 1 ? " open" : ""}>
      <summary>Browser sources · ${read} of ${sources.length} pages read</summary>
      ${sources.map((s) => {
        const unread = s.status === "unread";
        return `<section class="rt-pc__source">
          <b>${E(s.title || s.requested)}</b> <span class="rt-pc__source-state">${unread ? "Unread" : "Read"}</span>
          <div>${unread ? E(s.requested) : sourceLink(s.url)}</div>
          ${!unread && s.requested !== s.url ? `<small>Requested ${E(s.requested)}</small>` : ""}
          ${s.note ? `<small>${E(s.note)}</small>` : ""}
          ${(s.facts || []).map((f) => `<div class="rt-pc__fact"><b>${E(f.field)}</b> ${E(f.value)}
            <blockquote>${E(f.quote)}</blockquote>
            ${f.url !== s.url ? `<small>Source ${sourceLink(f.url)}</small>` : ""}
          </div>`).join("")}
          ${s.missing?.length ? `<small>Missing fields ${E(s.missing.join(", "))}</small>` : ""}
          ${s.excerpt ? `<blockquote>${E(s.excerpt)}</blockquote>` : ""}
        </section>`;
      }).join("")}
    </details>`;
  }
  function browserSummary(text) {
    const render = W.StrataRichText?.markdown;
    if (typeof render === "function") {
      try {
        return `<div class="st-bubble rt-pc__summary">${render(text)}</div>`;
      } catch (error) {
        console.warn("Alter could not format the browser result", error);
      }
    }
    return `<div>${E(text).replace(/\r\n?|\n/g, "<br>")}</div>`;
  }
  // a task Qwen started from the chat or Code box: what it is doing and a Stop button, right above the message box
  const strip = document.createElement("div"); strip.className = "rt-pclive"; strip.hidden = true; strip.setAttribute("role", "status");
  const comp = document.querySelector(".st-composer") || document.querySelector("form"); if (comp) comp.parentNode.insertBefore(strip, comp);
  const seen = new Set();                                          // ended background tasks the person has dealt with
  const last = (t) => { const s = t.steps[t.steps.length - 1], w = s && (DID[s.action] || [s.action, s.action]); return s ? `${E(w[/^(declined|refused|not run)/.test(s.result) ? 1 : 0])} ${E(String(s.control).slice(0, 90))}` : "Starting…"; };
  function live(d) {
    const mode = (W.StrataCode && W.StrataCode.mode && W.StrataCode.mode()) || "chat";        // a task shows where it was asked for: Chat or Code
    const rows = (d.tasks || []).filter((t) => t.by === mode && !seen.has(t.id));
    const k = mode + "/" + rows.map((t) => [t.id, t.steps.length, t.running, t.waiting].join()).join("|"); strip.hidden = !rows.length;
    if (strip.dataset.k === k) return; strip.dataset.k = k;
    strip.innerHTML = rows.map((t) => { const what = `<small title="${E(t.goal)}">${E(t.goal.slice(0, 60))}${t.goal.length > 60 ? "…" : ""}</small>`;
      return t.running ? `<div class="rt-pclive__row"><span><b>${t.waiting ? "Waiting its turn" : t.app === "Alter's browser" ? "Using Alter's browser" : "Using your apps"}</b> ${t.waiting ? "" : last(t)}${rows.length > 1 || t.waiting ? what : ""}</span><button type="button" class="rt-f__btn rt-pc__stop" data-live-stop="${E(t.id)}">Stop</button></div>`
        : `<div class="rt-pclive__row"><span><b>${t.done ? "Finished" : "Not done"}</b> ${what}</span><button type="button" class="rt-f__btn" data-live-ask="${E(t.id)}">Ask for the result</button><button type="button" class="rt-f__btn" data-live-ok="${E(t.id)}" aria-label="Dismiss">✕</button></div>`; }).join("");
  }
  strip.addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return; const {liveStop, liveAsk, liveOk} = b.dataset;
    if (liveStop) { try { draw(await api("/stop", {id: liveStop})); } catch (err) { say("warn", "Computer", err.message); } return; }
    seen.add(liveAsk || liveOk); strip.dataset.k = "x";
    api("/dismiss", {id: liveAsk || liveOk}).catch(() => {});      // remembered by Alter, so a refresh or the phone does not bring it back
    if (liveAsk) { const box = (document.querySelector(".st-composer") || document).querySelector("textarea"); if (box) { box.value = `What is the result of the task ${liveAsk}?`; box.dispatchEvent(new Event("input", {bubbles: true})); box.focus(); } }
    poll();
  });
  function draw(d) {
    live(d);
    const t = d.task, run = !!(t && t.running), some = (d.tasks || []).filter((x) => x.running).length;
    $('[data-pc="stop"]').hidden = !some; $('[data-pc="stop"]').textContent = some > 1 ? `Stop all ${some}` : "Stop now";
    W.StrataSidebar.badge("computer", some);
    if (!t) { $("[data-pc-out]").innerHTML = drawn = ""; return; }
    const now = JSON.stringify(t); if (now === drawn) return;        // redrawing would close an opened "Evidence"
    drawn = now;
    const sources = t.sources || [], read = sources.filter((s) => s.status === "read");
    const partial = read.some((s) => s.excerpt || s.facts?.length) && sources.some((s) => s.status === "unread");
    const state = t.waiting ? ["wait", "Waiting its turn"]
      : run ? ["wait", "Working"]
      : partial ? ["warn", `Partial result · ${read.length} of ${sources.length} pages read`]
      : t.done && t.verified ? ["ok", "Done, and checked"]
      : t.done ? ["warn", (t.parts || []).some((p) => p.state === "not met") ? "Says done, but something is not right" : "Done, but not all of it could be checked"]
      : ["warn", "Not done"];
    const summary = !t.summary ? "" : t.app === "Alter's browser" ? browserSummary(t.summary) : `<div>${E(t.summary)}</div>`;
    const html = `<div class="rt-ft__card"><div class="rt-ft__h">${E(t.app || "Apps of its choice")}${t.by ? ` · ${t.by === "brief" ? "for your morning brief" : `asked by Qwen in ${t.by === "code" ? "Code" : "Chat"}`}` : ""}</div><div>${E(t.goal)}</div>
      <div><span class="rt-int__pill rt-int__pill--${state[0]}">${state[1]}</span>${run ? "" : ` <small>${t.secs} s</small>`}</div>
      <ol class="rt-pc__steps">${t.steps.map(stepHtml).join("")}</ol>
      ${summary}${sourceCards(sources, read.length)}${(t.parts || []).length ? `<div class="rt-f__lab">Checked part by part</div><ul class="rt-pc__parts">${t.parts.map(partHtml).join("")}</ul>` : ""}</div>`;
    const set = () => { $("[data-pc-out]").innerHTML = html; }; if ($("[data-ac]").open && $("[data-ac-find]")) steady(set); else set();
  }
  async function poll() {
    clearTimeout(timer);
    let run = false;
    try { const d = await api("/status"); draw(d); run = (d.tasks || []).some((t) => t.running); } catch (e) { /* the host is restarting */ }
    if (!document.hidden) timer = setTimeout(poll, run ? 1000 : W.StrataSidebar.isOpen("computer") ? 5000 : 2500);
  }
  // ---- accounts: the sites Alter may use. A password goes in here and never comes back out.
  let acc = null, acTimer = null, asking = "";
  const day = (t) => t ? new Date(t * 1000).toLocaleDateString(undefined, {day: "numeric", month: "short"}) : "";
  const opts = (now, rows) => rows.map(([v, l]) => `<option value="${v}"${v === now ? " selected" : ""}>${l}</option>`).join("");
  const KIND = {money: "Money site: Alter only reads here. It never trades, pays or moves money.", mail: "Main email or Google/Microsoft sign-in: no password is saved."};
  const openNow = (a) => (acc.signing_all || []).includes(a.id);
  const loginOf = (a) => (a.login && a.login.state) || "unchecked";
  const LOGIN = {yes: ["ok", "✓ Signed in"], no: ["dim", "Not signed in"], unchecked: ["dim", "Not checked yet"]};
  const pill = (a) => { const p = openNow(a) ? ["wait", "Sign-in window open"] : LOGIN[loginOf(a)] || (a.signed_in ? ["dim", "Sign-in opened, can't confirm"] : LOGIN.no); return `<span class="rt-int__pill rt-int__pill--${p[0]}">${p[1]}</span>`; };
  const accHtml = (a) => `<li class="rt-ac__row"><div class="rt-ac__h"><b>${E(a.name)}</b>${pill(a)}<small>${E(a.url.replace(/^https?:\/\//, "").replace(/\/$/, ""))}</small></div>
    <div class="rt-ac__set"><label>Read <select class="rt-f__sel" data-ac-set="read" data-id="${E(a.id)}">${opts(a.read, [["allow", "Always"], ["ask", "Ask first"]])}</select></label>
      ${a.kind === "money" ? "" : `<label>Make changes <select class="rt-f__sel" data-ac-set="change" data-id="${E(a.id)}">${opts(a.change, [["ask", "Ask each time"], ["allow", "Allow"], ["never", "Never"]])}</select></label>`}</div>
    ${KIND[a.kind] ? `<small>${KIND[a.kind]}</small>` : a.change === "allow" ? `<small>Sending, posting, paying and deleting still ask every time.</small>` : ""}
    <small>${openNow(a) ? "Checked once that window is closed." : loginOf(a) === "unknown" && a.signed_in ? `This site does not show Alter whether you are signed in. You opened its sign-in on ${day(a.signed_in)}.` : a.login && loginOf(a) !== "unknown" ? `Checked ${new Date(a.login.at * 1000).toLocaleString(undefined, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})}` : loginOf(a) === "unchecked" ? "Alter looks at this when nothing else is using its browser." : "Not signed in yet"}${a.used ? ` · used by Alter ${day(a.used)}` : ""}${a.password ? " · password saved" : ""}</small>
    ${asking === a.id ? `<form class="rt-ac__pw" data-id="${E(a.id)}"><input class="st-input" name="user" placeholder="User name or email" autocomplete="off" required>
      <input class="st-input" name="password" type="password" placeholder="Password" autocomplete="new-password" required>
      <small>Kept in Windows Credential Manager and filled in only on ${E(a.url.split("/")[2])}. Qwen never sees it. Codes sent to your phone stay with you.</small>
      <div class="rt-pv__acts"><button class="rt-f__btn rt-f__btn--main">Save password</button><button type="button" class="rt-f__btn" data-ac-do="cancel">Cancel</button></div></form>` : `<div class="rt-pv__acts">
      <button type="button" class="rt-f__btn" data-ac-do="signin" data-id="${E(a.id)}">${loginOf(a) === "yes" ? "Open again" : a.signed_in && loginOf(a) !== "no" ? "Open sign-in again" : "Sign in"}</button>
      ${!a.can_save_password ? "" : a.password ? `<button type="button" class="rt-f__btn" data-ac-do="drop-password" data-id="${E(a.id)}">Delete password</button>`
        : `<button type="button" class="rt-f__btn" data-ac-do="ask" data-id="${E(a.id)}">Save a password</button>`}
      <button type="button" class="rt-f__btn" data-ac-do="forget" data-id="${E(a.id)}" data-name="${E(a.name)}">Sign out and forget</button></div>`}</li>`;
  // Redraws only what has changed, and keeps the cursor and the place on the screen: while a sign-in window is open this runs every 2 s.
  const shown = new WeakMap();
  function put(el, html) { if (shown.get(el) === html) return; shown.set(el, html); el.innerHTML = html; }
  function steady(change) {
    const box = panel.el.closest(".rt-sb__body") || panel.el.parentElement, on = panel.el.contains(document.activeElement) ? document.activeElement : null;
    const key = on && on.dataset.id && ["acSet", "acDo"].filter((k) => on.dataset[k]).map((k) => `[data-${k === "acSet" ? "ac-set" : "ac-do"}="${on.dataset[k]}"][data-id="${CSS.escape(on.dataset.id)}"]`)[0];
    const seen = (e) => { const r = e.getBoundingClientRect(), v = box.getBoundingClientRect(); return r.height && r.bottom > v.top && r.top < v.bottom; };
    const at = [on, ...panel.el.querySelectorAll("[data-ac-found] summary, [data-ac-find]")].find((e) => e && seen(e)), top = at && at.getBoundingClientRect().top;
    change();
    const now = on && !on.isConnected && key ? panel.el.querySelector(key) : null; if (now) now.focus({preventScroll: true});
    const same = at && at.isConnected ? at : at === on ? now : null;
    if (same) box.scrollTop += same.getBoundingClientRect().top - top;
  }
  function drawAccounts() {
    const names = Object.fromEntries(acc.catalog.map((x) => [x.id, x.name])); acc.accounts.forEach((a) => { names[a.id] = a.name; });
    const body = $("[data-ac-body]");
    if (!$("[data-ac-find]")) body.innerHTML = `<div class="rt-f__note">Add a site, sign in once in Alter's own browser, and choose what Alter may do there. It is separate from your everyday Chrome.</div>
      <div data-ac-open></div><ul class="rt-ac__list" data-ac-list></ul>
      <label class="rt-f__lab" for="rt-ac-find">Add an app or website</label>
      <input class="st-input" id="rt-ac-find" data-ac-find type="search" autocomplete="off">
      <div data-ac-found></div>
      <details data-ac-logbox hidden><summary>When Alter used your accounts</summary><ul class="rt-ac__log" data-ac-log></ul></details>`;
    steady(() => {
      $("[data-ac-n]").textContent = acc.accounts.length ? `(${acc.accounts.length}, ${acc.accounts.filter((a) => loginOf(a) === "yes").length} signed in)` : "";
      $("[data-ac-find]").placeholder = `Search ${acc.catalog.length} apps, or type an address`;
      const on = acc.signing_all || [];
      put($("[data-ac-open]"), on.length ? `<div class="rt-ac__open" role="status"><div><b>Sign-in window open:</b> ${E(on.map((x) => names[x] || x).join(", "))}. Sign in there. Other sites open as a tab in the same window. Alter can use its browser again once that window is closed.</div>
        <button type="button" class="rt-f__btn rt-f__btn--main" data-ac-do="signin-done">Done, close it</button></div>` : "");
      put($("[data-ac-list]"), acc.accounts.map(accHtml).join(""));
      drawFound();
      $("[data-ac-logbox]").hidden = !acc.log.length;
      put($("[data-ac-log]"), acc.log.slice(0, 30).map((l) => `<li><small>${new Date(l.at * 1000).toLocaleString()} · ${E(names[l.account] || l.account)} · ${E(l.what)}</small></li>`).join(""));
    });
  }
  let lastQ = "";
  function drawFound() {
    const q = $("[data-ac-find]").value.trim().toLowerCase(), groups = {}, box = $("[data-ac-found]");
    const hits = acc.catalog.filter((x) => !x.added && (!q || `${x.name} ${x.group} ${x.domains.join(" ")}`.toLowerCase().includes(q)));
    hits.slice(0, q ? 40 : 400).forEach((x) => { (groups[x.group] = groups[x.group] || []).push(x); });
    const own = /^(https?:\/\/)?[^\s/]+(\.[a-z]{2,}|:\d+)([/:?].*)?$/i.test(q) ? `<button type="button" class="rt-ac__app" data-ac-do="add-url">Add ${E(q)}</button>` : "";
    const open = q === lastQ ? Object.fromEntries([...box.querySelectorAll("details")].map((x) => [x.dataset.g, x.open])) : {}; lastQ = q;      // groups stay as the person left them
    put(box, own + Object.entries(groups).map(([g, rows]) => `<details data-g="${E(g)}"><summary>${E(g)} (${rows.length})</summary><div class="rt-ac__apps">${
      rows.map((x) => `<button type="button" class="rt-ac__app" data-ac-do="add" data-id="${E(x.id)}">+ ${E(x.name)}</button>`).join("")}</div></details>`).join("")
      + (!own && !hits.length ? `<div class="rt-f__note">Not in the list. Type its address instead, such as example.com.</div>` : ""));
    box.querySelectorAll("details").forEach((x) => { x.open = x.dataset.g in open ? open[x.dataset.g] : !!q; });
  }
  function took(d) { acc = d; drawAccounts(); if (d.note) say("ok", "Accounts", d.note); again(); }
  function again() { clearTimeout(acTimer); if (acc && acc.signing) acTimer = setTimeout(accounts, 2000); }
  async function accounts() { try { const d = await api("/accounts"); if (!asking) return took(d); } catch (e) { /* the host is restarting */ } again(); }
  // a new account goes to the list above the search: show it, with its Sign in button ready
  async function added(path, body) {
    const before = new Set(acc.accounts.map((a) => a.id)), d = await api(path, body);
    $("[data-ac-find]").value = ""; took(d);
    const a = d.accounts.find((x) => !before.has(x.id)), b = a && $(`[data-ac-do="signin"][data-id="${CSS.escape(a.id)}"]`);
    if (b) { b.closest(".rt-ac__row").scrollIntoView({block: "center"}); b.focus({preventScroll: true}); }
  }
  async function onAllow(e) {
    const s = e.target.closest("[data-ac-set]"); if (!s) return;
    try { took(await api("/accounts/allow", {id: s.dataset.id, [s.dataset.acSet]: s.value})); } catch (err) { say("warn", "Accounts", err.message); accounts(); }
  }
  async function onPassword(e) {
    const f = e.target.closest(".rt-ac__pw"); if (!f) return; e.preventDefault();
    const body = {id: f.dataset.id, user: f.elements.user.value, password: f.elements.password.value}; f.reset();
    try { const d = await api("/accounts/password", body); asking = ""; took(d); } catch (err) { say("warn", "Accounts", err.message); }
  }
  async function onAccount(b) {
    const what = b.dataset.acDo, id = b.dataset.id;
    if (what === "ask") { asking = id; return drawAccounts(); }
    if (what === "cancel") { asking = ""; return drawAccounts(); }
    if (what === "forget" && !W.confirm(`Sign Alter out of ${b.dataset.name} and forget it? Your own Chrome is not affected.`)) return;
    if (what === "add-url") return added("/accounts/add", {url: $("[data-ac-find]").value.trim()});
    if (what === "add") return added("/accounts/add", {id});
    took(await api("/accounts/" + what, {id}));
  }
  async function onClick(e) {
    const ac = e.target.closest("[data-ac-do]");
    if (ac) { try { await onAccount(ac); } catch (err) { say("warn", "Accounts", err.message); } return; }
    const b = e.target.closest("[data-pc]"); if (!b) return;
    try {
      if (b.dataset.pc === "windows") return windows();
      if (b.dataset.pc === "stop") { draw(await api("/stop", {})); return poll(); }
      const v = $("#rt-pc-win").value, hwnd = v === "browser" ? v : +v, goal = $("#rt-pc-goal").value.trim();
      if (!goal) return say("warn", "Computer", "Say what should be done.");
      draw(await api("/start", {hwnd, goal})); poll();
    } catch (err) { say("warn", "Computer", err.message); }
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  poll();
  W.StrataComputer = {poll};
})(window);
