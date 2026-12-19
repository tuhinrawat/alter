// richtext-terminal.js - the Terminal panel of Strata's chat: what the persistent terminal (<Alter>\shell-tool\terminal_host.py)
// ran, live. Every command with its folder, status and output as it arrives, background jobs included. A Terminal button in
// the message bar opens and closes it; it opens by itself when a command starts. Restart gives a fresh PowerShell.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const composer = document.querySelector(".st-composer");
  const barRow = composer && composer.querySelector(".st-composer__bar");
  if (!composer || !barRow) return;

  const panel = document.createElement("section");
  panel.className = "rt-term"; panel.hidden = true; panel.setAttribute("aria-label", "Terminal");
  panel.innerHTML = `<div class="rt-term__head"><span class="rt-term__title">Terminal</span><span class="rt-term__cwd"></span>
    <span class="rt-term__btns"><button type="button" class="rt-term__btn" data-term-restart title="Start a fresh PowerShell: earlier variables and settings are dropped">Restart</button>
    <button type="button" class="rt-term__btn" data-term-close aria-label="Close the terminal panel">✕</button></span></div>
    <div class="rt-term__body" tabindex="0"><div class="rt-term__empty">No commands yet. When Qwen runs one (after you approve it), it shows here live.</div></div>`;
  composer.parentNode.insertBefore(panel, composer);
  const body = panel.querySelector(".rt-term__body");

  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "st-btn rt-term__toggle"; btn.title = "Show the terminal";
  btn.innerHTML = `<span aria-hidden="true">⌨</span> Terminal <span class="rt-term__badge" hidden></span>`;
  const settingsBtn = [...barRow.querySelectorAll("button")].find((b) => /settings/i.test(b.getAttribute("aria-label") || b.textContent));
  if (settingsBtn) settingsBtn.after(btn); else barRow.prepend(btn);
  const badge = btn.querySelector(".rt-term__badge");

  let rev = 0, autoOpened = false, failures = 0, last = 0, reachable = false;
  const nodes = new Map();      // entry id -> element

  const hl = (cmd) => {
    if (W.hljs && W.hljs.getLanguage("powershell")) { try { return W.hljs.highlight(cmd, {language: "powershell", ignoreIllegals: true}).value; } catch (e) {} }
    return E(cmd);
  };
  const STATUS = {waiting: ["waiting", "Waiting for you"], running: ["running", "Running"], background: ["running", "Background"],
                  done: ["ok", "Done"], failed: ["bad", "Failed"], denied: ["muted", "Denied"], cancelled: ["muted", "Cancelled"],
                  "not answered": ["muted", "Not answered"], note: ["muted", ""]};
  function paint(e) {
    let el = nodes.get(e.id);
    const atBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 40;
    if (!el) {
      el = document.createElement("div");
      el.className = "rt-term__entry";
      nodes.set(e.id, el);
      const empty = body.querySelector(".rt-term__empty");
      if (empty) empty.remove();
      body.append(el);
      while (body.children.length > 60) { const first = body.firstElementChild; for (const [k, v] of nodes) if (v === first) nodes.delete(k); first.remove(); }
    }
    const [cls, label] = STATUS[e.status] || ["muted", e.status];
    const extra = e.status === "done" || e.status === "failed" ? ` · exit ${e.exit ?? 0}${e.secs != null ? ` · ${e.secs} s` : ""}` : e.job ? ` · ${E(e.job)}` : "";
    if (e.kind === "note") {
      el.innerHTML = `<div class="rt-term__note">${E(e.output)}</div>`;
    } else {
      const head = `<div class="rt-term__cmdline"><span class="rt-term__prompt">PS ${E(e.cwd)}&gt;</span> <code class="hljs">${hl(e.command)}</code></div>`;
      const chip = `<span class="rt-term__chip rt-term__chip--${cls}">${E(label)}${extra}</span>`;
      const out = e.output ? `<pre class="rt-term__out">${E(e.output.replace(/\n+$/, ""))}</pre>` : "";
      // keep the output box (and its scroll) while it grows
      const prevOut = el.querySelector(".rt-term__out");
      if (prevOut && out && el.dataset.cmd === e.command) {
        el.querySelector(".rt-term__chip").outerHTML = chip;
        const stick = prevOut.scrollHeight - prevOut.scrollTop - prevOut.clientHeight < 30;
        prevOut.textContent = e.output.replace(/\n+$/, "");
        if (stick) prevOut.scrollTop = prevOut.scrollHeight;
      } else {
        el.innerHTML = `<div class="rt-term__row">${head}${chip}</div>${out}`;
        el.dataset.cmd = e.command;
      }
    }
    if (atBottom) body.scrollTop = body.scrollHeight;
  }
  async function poll() {
    try {
      const r = await fetch(`${BASE}/terminal?since=${rev}`, {cache: "no-store"});
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      failures = 0; reachable = true;
      if (d.rev < rev) { rev = 0; nodes.clear(); body.innerHTML = ""; return; }     // the terminal host was restarted
      rev = d.rev;
      panel.querySelector(".rt-term__cwd").textContent = d.cwd || "";
      for (const e of d.entries) {
        paint(e);
        const shown = W.StrataSidebar ? W.StrataSidebar.isOpen("terminal") : !panel.hidden;
        if ((e.status === "running" || e.status === "background") && !autoOpened && !shown) { autoOpened = true; open(true); }
      }
      const running = d.entries.length || nodes.size ? [...body.querySelectorAll(".rt-term__chip--running")].length : 0;
      badge.hidden = !running; badge.textContent = running ? String(running) : "";
      if (!W.StrataSidebar) btn.hidden = false;      // docked in the sidebar: the strip opens it
    } catch (e) { failures++; reachable = false; }
  }
  function open(on) {
    if (W.StrataSidebar) {                       // docked in the right sidebar: open or close that panel instead
      if (on) W.dispatchEvent(new Event("strata:terminal-open")); else W.StrataSidebar.hide();
      if (on) { body.scrollTop = body.scrollHeight; poll(); }
      return;
    }
    panel.hidden = !on;
    btn.setAttribute("aria-pressed", String(on));
    btn.title = on ? "Hide the terminal" : "Show the terminal";
    if (on) { body.scrollTop = body.scrollHeight; poll(); }
  }
  btn.addEventListener("click", () => open(panel.hidden));
  panel.addEventListener("click", async (e) => {
    if (e.target.closest("[data-term-close]")) return open(false);
    if (e.target.closest("[data-term-restart]")) {
      if (!confirm("Restart the terminal? Variables, functions and settings from earlier commands will be gone. Background jobs keep running.")) return;
      try { await fetch(`${BASE}/reset`, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"}); }
      catch (err) { if (typeof toast === "function") toast("warn", "Could not reach the terminal", String(err.message || err)); }
      poll();
    }
  });
  setInterval(() => {
    const writing = typeof busy !== "undefined" && !!busy;
    const running = !badge.hidden;
    const visible = W.StrataSidebar ? W.StrataSidebar.isOpen("terminal") : !panel.hidden;
    const gap = writing || running || visible ? 1000 : failures > 3 ? 30000 : 5000;
    if (Date.now() - last >= gap) { last = Date.now(); poll(); }
  }, 500);
  poll();
})(window);
