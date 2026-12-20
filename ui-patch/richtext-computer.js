// richtext-computer.js - the Computer panel (local add-on): the local model works one of your open Windows apps.
// You pick a window and write a goal. Every change shows up on the approval card above the message box first.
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
  let wins = null, timer = null;
  const panel = W.StrataSidebar.register({id: "computer", icon: "🖱", title: "Computer", mount(el) {
    el.innerHTML = `<div class="rt-pc">
      <div class="rt-f__note">Qwen works one open app for you through its buttons and fields. Your mouse does not move. You approve every change.</div>
      <label class="rt-f__lab" for="rt-pc-win">App window</label>
      <div class="rt-f__keyrow"><select class="rt-f__sel" id="rt-pc-win"></select><button type="button" class="rt-f__btn" data-pc="windows">Refresh</button></div>
      <label class="rt-f__lab" for="rt-pc-goal">What should be done</label>
      <textarea class="st-input" id="rt-pc-goal" rows="3" maxlength="2000" placeholder="Set the customer name to Asha Verma and save."></textarea>
      <div class="rt-pv__acts"><button type="button" class="rt-f__btn rt-f__btn--main" data-pc="start">Start</button>
        <button type="button" class="rt-f__btn rt-pc__stop" data-pc="stop" hidden>Stop now</button></div>
      <div data-pc-out></div><div class="rt-f__note" data-pc-blocked></div></div>`;
    el.addEventListener("click", onClick);
  }, show() { windows(); poll(); }});
  const $ = (s) => panel.el.querySelector(s);

  async function windows() {
    try { wins = await api("/windows"); } catch (e) { $("[data-pc-blocked]").textContent = e.message; return; }
    const sel = $("#rt-pc-win"), keep = sel.value;
    sel.innerHTML = wins.windows.map((w) => `<option value="${w.hwnd}">${E(w.app)} - ${E(w.title)}</option>`).join("") || `<option value="">No app Alter may use is open</option>`;
    if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
    $("[data-pc-blocked]").textContent = wins.blocked.length ? `Open but never used: ${wins.blocked.join(", ")}` : "";
  }
  const DID = {press: ["Pressed", "Not pressed:"], set_text: ["Typed into", "Not typed into"], set_number: ["Set", "Not set:"],
               open: ["Opened", "Not opened:"], close: ["Closed", "Not closed:"]};
  const stepHtml = (s) => { const w = DID[s.action] || [s.action, s.action];
    return `<li><b>${E(/^not known/.test(s.result) ? "Unclear:" : w[/^(declined|refused|not run)/.test(s.result) ? 1 : 0])}</b> ${E(s.control)}${s.text != null ? `: “${E(s.text)}”` : ""}
    <small>${E(s.result)}</small></li>`; };
  function draw(d) {
    const t = d.task, run = !!(t && t.running);
    $('[data-pc="start"]').disabled = run;
    $('[data-pc="stop"]').hidden = !run;
    W.StrataSidebar.badge("computer", run ? 1 : 0);
    if (!t) { $("[data-pc-out]").innerHTML = ""; return; }
    const state = run ? ["wait", "Working"] : t.done && t.verified ? ["ok", "Done, and checked"] : t.done ? ["warn", "Says done, but the check disagrees"] : ["warn", "Not done"];
    $("[data-pc-out]").innerHTML = `<div class="rt-ft__card"><div class="rt-ft__h">${E(t.app)}</div><div>${E(t.goal)}</div>
      <div><span class="rt-int__pill rt-int__pill--${state[0]}">${state[1]}</span>${run ? "" : ` <small>${t.secs} s</small>`}</div>
      <ol class="rt-pc__steps">${t.steps.map(stepHtml).join("")}</ol>
      ${t.summary ? `<div>${E(t.summary)}</div>` : ""}${t.done && t.why ? `<div class="rt-f__note">Check: ${E(t.why)}</div>` : ""}</div>`;
  }
  async function poll() {
    clearTimeout(timer);
    let run = false;
    try { const d = await api("/status"); draw(d); run = !!(d.task && d.task.running); } catch (e) { /* the host is restarting */ }
    if (run || W.StrataSidebar.isOpen("computer")) timer = setTimeout(poll, run ? 1000 : 5000);
  }
  async function onClick(e) {
    const b = e.target.closest("[data-pc]"); if (!b) return;
    try {
      if (b.dataset.pc === "windows") return windows();
      if (b.dataset.pc === "stop") { draw(await api("/stop", {})); return poll(); }
      const hwnd = +$("#rt-pc-win").value, goal = $("#rt-pc-goal").value.trim();
      if (!hwnd || !goal) return say("warn", "Computer", !hwnd ? "Open the app first, then press Refresh." : "Say what should be done.");
      draw(await api("/start", {hwnd, goal})); poll();
    } catch (err) { say("warn", "Computer", err.message); }
  }
  W.StrataComputer = {poll};
})(window);
