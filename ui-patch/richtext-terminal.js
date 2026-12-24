// richtext-terminal.js - the Terminal panel of Strata's chat: what the persistent terminal (<Alter>\shell-tool\terminal_host.py)
// ran, live, newest at the top. The ten newest runs stay in view; older ones fold into a collapsible you open if you want them.
// The bar at the bottom runs a command you type, like Claude Code's prompt. A Terminal button in the message bar opens and
// closes it; on desktop it opens by itself when a command starts. Restart gives a fresh PowerShell.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  const phone = W.matchMedia("(max-width: 720px)");
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const composer = document.querySelector(".st-composer");
  const barRow = composer && composer.querySelector(".st-composer__bar");
  if (!composer || !barRow) return;

  const panel = document.createElement("section");
  panel.className = "rt-term"; panel.hidden = true; panel.setAttribute("aria-label", "Terminal");
  panel.innerHTML = `<div class="rt-term__head"><span class="rt-term__title">Terminal</span><span class="rt-term__cwd"></span>
    <span class="rt-term__btns"><button type="button" class="rt-term__btn" data-term-restart title="Start a fresh PowerShell: earlier variables and settings are dropped">Restart</button>
    <button type="button" class="rt-term__btn" data-term-close aria-label="Close the terminal panel">✕</button></span></div>
    <form class="rt-term__runbar"><span class="rt-term__prompt">PS &gt;</span><input class="rt-term__input" type="text" aria-label="PowerShell command" placeholder="Run a command…" autocomplete="off" spellcheck="false"><button type="submit" class="rt-term__btn rt-term__submit">Run</button></form>
    <div class="rt-term__body" tabindex="0"><div class="rt-term__empty">No commands yet. When Qwen runs one (after you approve it), it shows here live.</div></div>`;
  composer.parentNode.insertBefore(panel, composer);
  const body = panel.querySelector(".rt-term__body");
  const input = panel.querySelector(".rt-term__input");

  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "st-btn rt-term__toggle"; btn.title = "Show the terminal";
  btn.innerHTML = `<span aria-hidden="true">⌨</span> Terminal <span class="rt-term__badge" hidden></span>`;
  const settingsBtn = [...barRow.querySelectorAll("button")].find((b) => /settings/i.test(b.getAttribute("aria-label") || b.textContent));
  if (settingsBtn) settingsBtn.after(btn); else barRow.prepend(btn);
  const badge = btn.querySelector(".rt-term__badge");

  let rev = 0, autoOpened = false, failures = 0, last = 0, reachable = false;
  const nodes = new Map();      // entry id -> element
  const KEEP = 10;              // newest runs shown in view; the rest fold into the older-runs group
  const history = []; let hi = 0;   // the commands this person typed, for the up/down recall
  const openIds = new Set(), closedIds = new Set();   // which runs the person opened or collapsed by hand
  let latestId = "";
  const runningIds = new Set();                       // a run still going: its output is worth watching live
  const isOpen = (id) => (runningIds.has(id) && !closedIds.has(id)) || (id === latestId && !closedIds.has(id)) || openIds.has(id);
  function applyOpen(id) { const n = nodes.get(id); if (n) n.classList.toggle("rt-term__open", isOpen(id)); }

  async function download(runId) {
    try {
      const response = await fetch(`${BASE}/terminal/output?run=${encodeURIComponent(runId)}`, {cache: "no-store"});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || String(response.status));
      const url = URL.createObjectURL(new Blob([data.output], {type: "text/plain;charset=utf-8"}));
      const link = document.createElement("a");
      link.href = url;
      link.download = `alter-terminal-${runId}.txt`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      if (typeof toast === "function") toast("warn", "Terminal transcript", String(err.message || err));
    }
  }
  W.StrataTerminal = {download};

  const hl = (cmd) => {
    if (W.hljs && W.hljs.getLanguage("powershell")) { try { return W.hljs.highlight(cmd, {language: "powershell", ignoreIllegals: true}).value; } catch (e) {} }
    return E(cmd);
  };
  const STATUS = {waiting: ["waiting", "Waiting for you"], running: ["running", "Running"], background: ["running", "Background"],
                  done: ["ok", "Done"], failed: ["bad", "Failed"], denied: ["muted", "Denied"], cancelled: ["muted", "Cancelled"],
                  "not answered": ["muted", "Not answered"], note: ["muted", ""]};
  // A short one-line preview of a command: its first line, cut so a long script still reads as one row.
  const preview = (cmd) => {
    const line = String(cmd).split(/\r?\n/)[0].trim();
    const rest = String(cmd).split(/\r?\n/).length - 1;
    const cut = line.length > 90 ? line.slice(0, 87) + "…" : line;
    return cut + (rest ? `  (+${rest} more line${rest === 1 ? "" : "s"})` : "");
  };
  function paint(e) {
    let el = nodes.get(e.id);
    if (!el) {
      const empty = body.querySelector(".rt-term__empty");
      if (empty) empty.remove();
      // every run folds whole: a one-line preview while closed, the full command and its output when open
      el = document.createElement("details");
      el.className = "rt-term__entry";
      el.dataset.id = e.id;
      nodes.set(e.id, el);
      const top = body.firstElementChild;           // newest at the top
      if (top) body.insertBefore(el, top); else body.append(el);
    }
    const [cls, label] = STATUS[e.status] || ["muted", e.status];
    const extra = e.status === "done" || e.status === "failed" ? ` · exit ${e.exit ?? 0}${e.secs != null ? ` · ${e.secs} s` : ""}` : e.job ? ` · ${e.job}` : "";
    const chip = `<span class="rt-term__chip rt-term__chip--${cls}">${E(label)}${E(extra)}</span>`;
    if (e.kind === "note") {
      el.innerHTML = `<summary class="rt-term__sum"><span class="rt-term__note">${E(e.output)}</span></summary>`;
    } else {
      // the summary is the preview; the full command and the output live under it
      const head = `<summary class="rt-term__sum"><span class="rt-term__preview"><span class="rt-term__prompt">PS ${E(e.cwd)}&gt;</span> <code>${E(preview(e.command))}</code></span>${chip}</summary>`;
      const full = `<div class="rt-term__cmdline"><span class="rt-term__prompt">PS ${E(e.cwd)}&gt;</span> <code class="hljs">${hl(e.command)}</code></div>`;
      const out = e.output ? `<pre class="rt-term__out">${E(e.output.replace(/\n+$/, ""))}</pre>` : "";
      const prevSum = el.querySelector(".rt-term__sum");
      if (prevSum && el.dataset.cmd === e.command) {
        prevSum.outerHTML = head;                                   // the chip and preview refresh as the run progresses
        const stick = el.querySelector(".rt-term__out") && el.querySelector(".rt-term__out").scrollHeight - el.querySelector(".rt-term__out").scrollTop - el.querySelector(".rt-term__out").clientHeight < 30;
        const oldOut = el.querySelector(".rt-term__out");
        if (oldOut) { oldOut.textContent = e.output.replace(/\n+$/, ""); if (stick) oldOut.scrollTop = oldOut.scrollHeight; }
        else if (out) el.querySelector(".rt-term__body-in").insertAdjacentHTML("beforeend", out);
      } else {
        el.innerHTML = `${head}<div class="rt-term__body-in">${full}${out}</div>`;
        el.dataset.cmd = e.command;
      }
      if (e.outcome?.transcript_id && !el.querySelector("[data-term-download]")) {
        el.querySelector(".rt-term__body-in").insertAdjacentHTML("beforeend",
          `<button type="button" class="rt-term__btn" data-term-download="${E(e.outcome.transcript_id)}">Download full output</button>`);
      }
    }
    applyOpen(e.id);
  }
  // Newest first: the KEEP newest runs stay in view (newest at the top), older ones fold into a group.
  function arrange(entries) {
    const el = (id) => { let n = nodes.get(id); if (!n) { paint(entries.find((e) => e.id === id) || {id}); n = nodes.get(id); } return n; };
    const recent = entries.slice(-KEEP), older = entries.slice(0, -KEEP);   // entries are oldest-first
    let olderBox = body.querySelector(".rt-term__older");
    if (!olderBox && older.length) {
      olderBox = document.createElement("details");
      olderBox.className = "rt-term__older";
      olderBox.innerHTML = `<summary class="rt-term__older-sum"></summary><div class="rt-term__older-list"></div>`;
    }
    if (olderBox) {
      olderBox.querySelector(".rt-term__older-sum").textContent =
        `${older.length} older run${older.length === 1 ? "" : "s"}`;
      const list = olderBox.querySelector(".rt-term__older-list");
      for (const e of older) list.appendChild(el(e.id));                    // oldest at the bottom of the fold
      body.append(olderBox);                                                // the fold sits at the very bottom
    } else if (olderBox) {
      olderBox.remove();
    }
    // the recent ones, newest at the very top, above the fold
    for (const e of [...recent].reverse()) {
      const n = el(e.id);
      if (olderBox) body.insertBefore(n, olderBox); else body.prepend(n);
    }
    for (const e of entries) applyOpen(e.id);          // the latest stays open, the rest as the person left them
    // anything the host no longer has leaves the panel
    const live = new Set(entries.map((e) => e.id));
    for (const [id, n] of nodes) if (!live.has(id)) { n.remove(); nodes.delete(id); }
    const empty = body.querySelector(".rt-term__empty");
    if (empty && entries.length) empty.remove();
  }
  // A command the person typed: run it in the same PowerShell, newest first like any other run.
  async function runUserCommand() {
    const cmd = input.value.trim();
    if (!cmd) return;
    input.value = "";
    history.push(cmd); hi = history.length;
    try {
      const r = await fetch(`${BASE}/termrun`, {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({command: cmd})});
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || String(r.status));
      await poll();                                    // the new entry shows up right away
    } catch (err) {
      input.value = cmd;
      if (typeof toast === "function") toast("warn", "Terminal", String(err.message || err));
    }
  }
  async function poll() {
    try {
      const r = await fetch(`${BASE}/terminal?since=${rev}&full=1`, {cache: "no-store"});
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      failures = 0; reachable = true;
      if (d.rev < rev) { rev = 0; nodes.clear(); body.innerHTML = ""; return; }     // the terminal host was restarted
      rev = d.rev;
      panel.querySelector(".rt-term__cwd").textContent = d.cwd || "";
      const runningNow = [];
      runningIds.clear();
      for (const e of d.entries) {
        paint(e);
        if (e.status === "running" || e.status === "background" || e.status === "waiting") { runningIds.add(e.id); runningNow.push(e); }
      }
      if (d.entries.length) latestId = d.entries[d.entries.length - 1].id;    // the newest run stays open on its own
      arrange(d.entries);
      const shown = W.StrataSidebar ? W.StrataSidebar.isOpen("terminal") : !panel.hidden;
      if (runningNow.length && !autoOpened && !shown && !phone.matches) { autoOpened = true; open(true); }
      badge.hidden = !runningNow.length; badge.textContent = runningNow.length ? String(runningNow.length) : "";
      if (!W.StrataSidebar) btn.hidden = false;      // docked in the sidebar: the strip opens it
    } catch (e) { failures++; reachable = false; }
  }
  function open(on) {
    if (W.StrataSidebar) {                       // docked in the right sidebar: open or close that panel instead
      if (on) W.dispatchEvent(new Event("strata:terminal-open")); else W.StrataSidebar.hide();
      if (on) { body.scrollTop = 0; poll(); }        // the newest run is at the top
      return;
    }
    panel.hidden = !on;
    btn.setAttribute("aria-pressed", String(on));
    btn.title = on ? "Hide the terminal" : "Show the terminal";
    if (on) { body.scrollTop = 0; poll(); }
  }
  btn.addEventListener("click", () => open(panel.hidden));
  // the person's own choice of which runs stay open outranks the default
  body.addEventListener("toggle", (e) => {
    const el = e.target.closest(".rt-term__entry");
    if (!el || !el.dataset.id) return;
    const id = el.dataset.id;
    if (el.open) { openIds.add(id); closedIds.delete(id); } else { closedIds.add(id); openIds.delete(id); }
  }, true);
  panel.addEventListener("click", async (e) => {
    const output = e.target.closest("[data-term-download]");
    if (output) return download(output.dataset.termDownload);
    if (e.target.closest("[data-term-close]")) return open(false);
    if (e.target.closest("[data-term-restart]")) {
      if (!confirm("Restart the terminal? Variables, functions and settings from earlier commands will be gone. Background jobs keep running.")) return;
      try { await fetch(`${BASE}/reset`, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"}); }
      catch (err) { if (typeof toast === "function") toast("warn", "Could not reach the terminal", String(err.message || err)); }
      poll();
    }
  });
  input.form.addEventListener("submit", (e) => { e.preventDefault(); runUserCommand(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowUp" && history.length) { e.preventDefault(); hi = Math.max(0, hi - 1); input.value = history[hi] || ""; }
    else if (e.key === "ArrowDown") { e.preventDefault(); hi = Math.min(history.length, hi + 1); input.value = hi === history.length ? "" : history[hi] || ""; }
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
