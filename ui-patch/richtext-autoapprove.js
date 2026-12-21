/* richtext-autoapprove.js - the switch next to "Keep going": Alter approves every card by itself, in Chat and Code, until it is turned off.
   The setting lives in the host, so it holds on every device and after restarts. */
(function (W) {
  if (!W.StrataHostBase) return;
  const spot = document.querySelector("#composer") || document.querySelector(".st-composer");
  if (!spot) return;
  const b = document.createElement("button"); b.type = "button"; b.className = "rt-goal rt-auto rt-sw"; b.setAttribute("role", "switch");
  b.title = "When on, every approval card is answered yes by itself, in Chat and Code, until you turn it off. Money, passwords, codes, CAPTCHAs and security settings stay blocked; Stop still works.";
  let now = false;
  const draw = () => { b.setAttribute("aria-checked", String(now)); b.innerHTML = '<span class="rt-sw__track" aria-hidden="true"></span><span class="rt-sw__label">Auto-approve</span>'; };
  async function call(path, body) {
    const r = await fetch(W.StrataHostBase + "/autoapprove" + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`); return d;
  }
  async function load() { try { now = !!(await call("/state")).on; } catch (e) { /* the host is restarting */ } draw(); }
  b.addEventListener("click", async () => {
    if (!now && !W.confirm("Turn on auto-approve?\n\nAlter will run every command, change files, work your apps and websites, send messages and go online without asking you, in Chat and Code, until you turn this off.\n\nA web page or an email it reads could try to steer it, and nobody would stop that.\n\nStill blocked: trading or moving money, passwords and codes, CAPTCHAs and security settings. Stop still works.")) return;
    try { now = !!(await call("/set", {on: !now})).on; } catch (e) { if (typeof toast === "function") toast("warn", "Auto-approve", e.message); }
    draw();
  });
  draw(); (document.querySelector(".rt-goal:not(.rt-auto)") || spot).insertAdjacentElement("afterend", b);
  load(); document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
})(window);
