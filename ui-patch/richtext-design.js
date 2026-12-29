/* richtext-design.js - the "Design" switch next to Auto-approve. On: every request may be a design, so the guide, a starter template and the review
   of each page are used in Chat and Code. Off: they are used when a request clearly asks for a mockup, page or app screen. The setting lives in the host. */
(function (W) {
  if (!W.StrataHostBase) return;
  const spot = document.querySelector("#composer") || document.querySelector(".st-composer");
  if (!spot) return;
  const b = document.createElement("button"); b.type = "button"; b.className = "rt-goal rt-auto rt-design rt-sw"; b.setAttribute("role", "switch");
  let now = false, browser = true;
  const draw = () => {
    W.AlterDesignMode = now;
    b.title = "Design mode: Alter follows its design guide, starts from a template, then opens each page at computer and phone size, looks at it and fixes what is wrong (up to 3 rounds)." +
      (browser ? "" : " The mockup browser is not installed, so pages are not checked.");
    b.setAttribute("aria-checked", String(now)); b.innerHTML = '<span class="rt-sw__track" aria-hidden="true"></span><span class="rt-sw__label">Design</span>';
  };
  async function call(path, body) {
    const r = await fetch(W.StrataHostBase + "/design" + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`); return d;
  }
  async function load() { try { const d = await call("/state"); now = !!d.on; browser = d.browser !== false; } catch (e) { /* the host is restarting */ } draw(); }
  b.addEventListener("click", async () => {
    try { now = !!(await call("/set", {on: !now})).on; } catch (e) { if (typeof toast === "function") toast("warn", "Design mode", e.message); }
    draw();
  });
  draw(); (document.querySelector(".rt-auto") || document.querySelector(".rt-goal") || spot).insertAdjacentElement("afterend", b);
  load(); document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
})(window);
