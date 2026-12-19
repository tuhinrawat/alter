// richtext-turbo.js - the Turbo button next to Unload (local add-on). Turbo = our additions on top of stock Strata: these
// page add-ons, the web search and terminal tools, the 2 GB GPU memory reserve, and the terminal / Code mode agent. The model
// switcher checks and repairs them every minute by itself (<Alter>\turbo\turbo.py); this button shows the state and asks
// for a check right now.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  // the Unload button gets its label only once Strata reports its state: wait for it (up to 30 s) instead of giving up
  const findUnload = () => [...document.querySelectorAll("header button")].find((b) => /unload/i.test(b.getAttribute("aria-label") || b.textContent));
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
  let busy = false;
  function show(r) {
    const ok = r && r.ok;
    btn.classList.toggle("rt-turbo--ok", !!ok);
    btn.classList.toggle("rt-turbo--warn", r && r.ok === false);
    label.textContent = r && r.ok === false ? "⚡ Back to Alter" : "⚡ Alter";
    btn.title = !r ? "Alter: checking…"
      : ok ? "Alter is in place: page add-ons, web search, terminal and integration tools, 2 GB GPU memory reserve, terminal and Code mode agent, Remote. Checked every minute; click to check now."
      : "Something is missing: " + (r.problems || []).join("; ") + ". Click to repair.";
  }
  async function status() {
    try { const r = await fetch(BASE + "/turbo/status", {cache: "no-store"}); show(await r.json()); }
    catch (e) { show({ok: false, problems: ["the terminal / Code mode agent is not reachable"]}); }
  }
  btn.addEventListener("click", async () => {
    if (busy) return;
    busy = true; label.textContent = "⚡ Checking…";
    try {
      const r = await (await fetch(BASE + "/turbo/repair", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"})).json();
      show(r);
      const msg = (r.fixed && r.fixed.length ? "Repaired: " + r.fixed.join("; ") + ". " : "Everything was already in place. ") +
        (r.problems && r.problems.length ? "Still wrong: " + r.problems.join("; ") + ". " : "") +
        (r.needs_reload ? "Reload the model (switcher) to use the repaired settings." : "") +
        (r.fixed && r.fixed.some((f) => /page add-ons/.test(f)) ? " Refresh this page to load the updated add-ons." : "");
      if (typeof toast === "function") toast(r.ok ? "success" : "warn", r.ok ? "Alter is in place" : "Alter needs attention", msg, 9000);
    } catch (e) {
      if (typeof toast === "function") toast("warn", "Could not reach Alter", "The terminal / Code mode agent did not answer: " + e.message, 9000);
    }
    busy = false;
  });
  status();
  setInterval(status, 60000);
  }
})(window);
