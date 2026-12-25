// richtext-turbo.js - the Turbo button next to Unload (local add-on). Turbo = our additions on top of stock Strata: these
// page add-ons, the web search and terminal tools, the 2 GB GPU memory reserve, and the terminal / Code mode agent. The model
// switcher checks and repairs them every minute by itself (<Alter>\turbo\turbo.py); this button shows the state and asks
// for a check right now. Build stamps distinguish this tab, the served assets, and the running host.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  // the Unload button gets its label only once Strata reports its state: wait for it (up to 30 s) instead of giving up
  const findUnload = () => document.querySelector("header #unload-btn") || [...document.querySelectorAll("header button")].find((b) => /unload/i.test(b.getAttribute("aria-label") || b.textContent));
  let tries = 0;
  (function wait() {
    const u = findUnload();
    if (u) return build(u);
    if (++tries < 60) setTimeout(wait, 500);
  })();
  function build(unload) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "st-btn rt-turbo";
  btn.innerHTML = `<span class="rt-turbo__dot" aria-hidden="true"></span><span class="rt-turbo__label">⚡ Alter</span>`;
  unload.before(btn);
  const label = btn.querySelector(".rt-turbo__label");
  const loaded = W.StrataLoadedBuild;
  let busy = false, request = 0;
  const revision = (id) => typeof id === "string" && /^[a-f0-9]{64}$/.test(id);
  const build = (d) => revision(d?.ui) && revision(d?.host);
  async function json(path, options = {}) {
    const response = await fetch(BASE + path, {cache: "no-store", ...options});
    return response.json();
  }
  async function servedBuild() {
    const response = await fetch("/web/richtext-build.js", {cache: "no-store"});
    if (!response.ok) return null;
    const match = /^window\.StrataLoadedBuild = (\{[^\r\n]*\});\s*$/.exec(await response.text());
    return match ? JSON.parse(match[1]) : null;
  }
  async function update(report) {
    const [served, health] = await Promise.all([
      servedBuild().catch(() => null), json("/health").catch(() => null)
    ]);
    const expected = build(report?.deployment) ? report.deployment : served;
    if (!build(expected) || !build(served) || served.ui !== expected.ui || served.host !== expected.host) {
      return ["UI update unverified", "Check again to verify the served files against the installed update. Refresh Alter if the page add-ons were repaired."];
    }
    if (!health?.ok) return ["Terminal host unavailable", "Start the terminal host from Switcher, then check again."];
    if (health.host_revision === null) return ["Host update unverified", "The running host could not identify its build."];
    const refresh = loaded?.ui !== expected.ui;
    const restart = health.host_revision !== expected.host;
    if (refresh && restart) return ["Refresh and restart host", "Finish active tasks, restart the terminal host, then refresh Alter."];
    if (refresh) return ["Refresh Alter", "Refresh this tab to load the installed UI update."];
    if (restart) return ["Restart terminal host", "Finish active tasks and restart the terminal host to load the installed update."];
    return ["Update verified", "This tab and the terminal host match the installed Alter build."];
  }
  function show(report, state) {
    const [title, detail] = state, verified = title === "Update verified";
    const problems = (report?.problems || []).join("; ");
    btn.classList.toggle("rt-turbo--ok", verified && !problems);
    btn.classList.toggle("rt-turbo--warn", !verified || !!problems);
    label.textContent = "⚡ " + (verified && problems ? "Back to Alter" : title);
    btn.title = `${detail} ${problems ? problems + ". " : ""}Click to check and repair Alter’s setup.`;
  }
  async function status() {
    if (busy) return;
    const id = ++request;
    const r = await json("/turbo/status").catch(() => null);
    const state = await update(r);
    if (request === id) show(r, state);
  }
  btn.addEventListener("click", async () => {
    if (busy) return;
    busy = true; request++; label.textContent = "⚡ Checking…";
    try {
      const r = await json("/turbo/repair", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
      const state = await update(r);
      show(r, state);
      const msg = (r.fixed && r.fixed.length ? "Repaired: " + r.fixed.join("; ") + ". " : "Everything was already in place. ") +
        (r.problems && r.problems.length ? "Still wrong: " + r.problems.join("; ") + ". " : "") +
        (r.needs_reload ? "Reload the model in Switcher to use the repaired settings. " : "") + state[1];
      if (typeof toast === "function") toast(r.ok && state[0] === "Update verified" ? "success" : "warn", state[0], msg, 9000);
    } catch (e) {
      if (typeof toast === "function") toast("warn", "Could not reach Alter", "The terminal / Code mode agent did not answer: " + e.message, 9000);
    } finally {
      busy = false;
      if (label.textContent === "⚡ Checking…") status();
    }
  });
  status();
  setInterval(status, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) status(); });
  }
})(window);
