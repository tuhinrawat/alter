// richtext-shell.js - the Run / Deny bar for the chat's shell tool (<Alter>\shell-tool\shell_mcp.py). While a reply is being
// written the page asks the tool's approval endpoint (127.0.0.1:8092) what is waiting; each command waits for a click here.
// Nothing is approved by a key press, so typing in the message box can never run a command.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const composer = document.querySelector(".st-composer") || document.querySelector("form");
  if (!composer) return;
  const bar = document.createElement("div");
  bar.className = "rt-approve"; bar.hidden = true;
  bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "Commands waiting for your approval");
  composer.parentNode.insertBefore(bar, composer);
  let shown = "", failures = 0, lastPoll = 0, timeout = 300;

  function codeHtml(cmd) {
    if (W.hljs && W.hljs.getLanguage("powershell")) {
      try { return W.hljs.highlight(cmd, {language: "powershell", ignoreIllegals: true}).value; } catch (e) {}
    }
    return E(cmd);
  }
  // Only the tab whose reply is being written can approve: every open Strata page sees the same queue, and a tab that is
  // not asking has no idea why the command is wanted.
  const mine = (i) => i && i.kind === "desktop" ? true       // started by hand in the Computer panel, with the goal on the card
                                       : (i && i.session ? !!(W.StrataCode && W.StrataCode.activeSession() === i.session)
                                       : typeof busy !== "undefined" && !!busy);
  const diffHtml = (d) => String(d || "").split("\n").slice(0, 400).map((l) => {
    const c = l.startsWith("+++") || l.startsWith("---") ? "h" : l.startsWith("@@") ? "at" : l[0] === "+" ? "add" : l[0] === "-" ? "del" : "ctx";
    return `<span class="rt-diff--${c}">${E(l) || " "}</span>`;
  }).join("\n");
  function draw(items) {
    const key = items.map((i) => i.id + (mine(i) ? "m" : "o")).join(",");
    if (!items.length) { shown = ""; bar.hidden = true; bar.innerHTML = ""; return; }   // nothing waiting: always clear the bar
    if (key === shown) { for (const i of items) { const t = bar.querySelector(`[data-age="${i.id}"]`); if (t) t.textContent = `${Math.max(0, timeout - i.age_s)} s left`; } return; }
    shown = key;
    bar.hidden = !items.length;
    bar.innerHTML = items.map((i) => `
      <div class="rt-approve__item">
        <div class="rt-approve__head"><span class="rt-approve__title">${i.agent ? `<span class="rt-approve__agent">${E(i.agent)} helper</span> ` : ""}${i.kind === "edit" ? "Qwen wants to change a file" : i.kind === "write" ? "Qwen wants to create a file" : i.kind === "outbound" ? "Qwen wants to send this to the internet" : i.kind === "desktop" ? (i.app && i.app !== "Windows" ? `Qwen wants to make changes in ${E(i.app)}` : "Qwen wants to use an app") : (i.require_approval ? "Run project command" : "Qwen wants to run a command") + (i.background ? " in the background" : "")}</span>
          <span class="rt-approve__age" data-age="${E(i.id)}">${Math.max(0, timeout - i.age_s)} s left</span></div>
        ${i.goal ? `<div class="rt-approve__why">${i.by ? "Qwen's task" : "Your goal"}: ${E(i.goal)}</div>` : ""}
        ${i.description && !i.diff ? `<div class="rt-approve__why">${E(i.description)}</div>` : ""}
        ${i.advice ? `<div class="rt-approve__advice rt-approve__advice--${E(i.advice.advice)}"><b>${{go: "Frontier check: looks fine", caution: "Frontier check: be careful", stop: "Frontier check: advises against this"}[i.advice.advice] || "Frontier check"}</b> ${E(i.advice.reason)} <span>${E((i.advice.model || "").split("/").pop())}</span></div>` : ""}
        ${i.diff ? `<div class="rt-approve__path">${E(i.path)}</div><pre class="rt-approve__diff">${diffHtml(i.diff)}</pre>`
                 : i.steps ? `<ol class="rt-approve__steps${i.steps.length > 1 ? "" : " rt-approve__steps--one"}">${i.steps.map((s) => `<li>${E(s.what)}${/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(s.picture || "") ? `<span class="rt-approve__pic"><img alt="The place that will be clicked, in the middle" src="${s.picture}"></span>` : ""}${s.text == null ? "" : `<pre class="rt-approve__cmd">${E(s.text) || "(empty)"}</pre>`}${
                     s.warn ? `<div class="rt-approve__warn">${E(s.warn)}</div>` : ""}</li>`).join("")}</ol>`
                 : `<pre class="rt-approve__cmd"><code class="hljs">${i.kind === "desktop" || i.kind === "outbound" ? E(i.command) : codeHtml(i.command)}</code></pre>`}
        <div class="rt-approve__foot"><span class="rt-approve__cwd">in ${E(i.cwd)}</span>
          <span class="rt-approve__btns"><button type="button" class="st-btn rt-approve__deny" data-shell-decide="deny" data-id="${E(i.id)}">Deny</button>
          ${mine(i) && i.session && (i.kind || "command") === "command" && !i.diff && !i.require_approval ? `<button type="button" class="st-btn rt-approve__always" data-shell-always data-session="${E(i.session)}" data-id="${E(i.id)}" title="Run it now, and run this exact command without asking in this project from now on">Always allow</button>` : ""}
          ${mine(i) ? `<button type="button" class="st-btn st-btn--primary rt-approve__run" data-shell-decide="allow" data-id="${E(i.id)}">${i.diff ? "Apply" : i.kind === "desktop" ? (i.steps && i.steps.length > 1 ? `Allow all ${i.steps.length}` : "Allow") : i.kind === "outbound" ? "Send" : "Run"}</button>` : ""}</span></div>
        ${mine(i) ? "" : `<div class="rt-approve__other">Asked by a reply in another Strata tab or window, so it can only be run from there.</div>`}
      </div>`).join("");
    if (document.hidden === false && !bar.closest("dialog")) bar.querySelector(".rt-approve__run")?.scrollIntoView({block: "nearest"});
  }
  async function poll() {
    try {
      const r = await fetch(BASE + "/pending", {cache: "no-store"});
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      timeout = d.timeout_s || timeout;
      failures = 0;
      draw(d.pending || []);
    } catch (e) { failures++; draw([]); }
  }
  bar.addEventListener("click", async (e) => {
    const al = e.target.closest("[data-shell-always]");
    if (al) {
      bar.querySelectorAll("button").forEach((x) => { x.disabled = true; });
      try {
        await fetch(BASE + "/agent/allow", {method: "POST", headers: {"Content-Type": "application/json"},
                                            body: JSON.stringify({session: al.dataset.session, id: al.dataset.id})});
      } catch (err) { if (typeof toast === "function") toast("warn", "Could not reach the terminal", String(err.message || err)); }
      shown = "\u0000"; poll(); return;
    }
    const b = e.target.closest("[data-shell-decide]");
    if (!b) return;
    bar.querySelectorAll("button").forEach((x) => { x.disabled = true; });
    try {
      await fetch(BASE + "/decide", {method: "POST", headers: {"Content-Type": "application/json"},
                                     body: JSON.stringify({id: b.dataset.id, decision: b.dataset.shellDecide})});
    } catch (err) { if (typeof toast === "function") toast("warn", "Could not reach the shell tool", String(err.message || err)); }
    shown = "\u0000"; poll();                 // force a redraw from what the tool says now
  });
  // ask once a second while a reply is being written (tools only run then), and now and then otherwise
  setInterval(() => {
    const writing = (typeof busy !== "undefined" && !!busy) || !!(W.StrataCode && W.StrataCode.activeSession());
    const gap = writing || shown ? 1000 : failures > 3 ? 30000 : 10000;
    if (Date.now() - lastPoll >= gap) { lastPoll = Date.now(); poll(); }
  }, 1000);
})(window);
