/* richtext-plan.js - the plan of a longer job, above the message box: its steps, what is held back and why, the facts, and what your yes covers.
   Everything comes from the host (/plan/status); here nothing is decided except taking the yes back. */
(function (W) {
  if (!W.StrataHostBase) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const box = document.createElement("details"); box.className = "rt-plan"; box.hidden = true;
  const comp = document.querySelector(".st-composer") || document.querySelector("form"); if (!comp) return; comp.parentNode.insertBefore(box, comp);
  let timer = null, drawn = "";
  const count = (n, one, many) => n ? `${n} ${n === 1 ? one : many}` : "";
  const MARK = {done: ["✓", "Done"], doing: ["…", "Under way"], held: ["⏸", "Held back until its facts are ready"], open: ["○", "Not done yet"]};
  function draw(p) {
    const now = JSON.stringify(p); if (now === drawn) return; drawn = now; box.hidden = !p; if (!p) return;
    const c = p.covers, list = c ? [count(c.websites, "website", "websites"), count(c.windows, "window", "windows"), count(c.folders, "folder", "folders")].filter(Boolean).join(", ") : "";
    box.innerHTML = `<summary><b>Job plan</b> ${p.steps.filter((s) => s.state === "done").length} of ${p.steps.length} steps done</summary>
      <ol>${p.steps.map((s) => { const m = MARK[s.held ? "held" : s.state] || MARK.open; return `<li><span title="${m[1]}" aria-label="${m[1]}">${m[0]}</span> ${E(s.what)}${s.final ? ` <small>${s.held ? `waits for ${E(s.uses.join(", "))}` : "asks you first"}</small>` : ""}</li>`; }).join("")}</ol>
      ${p.facts.length ? `<div class="rt-plan__facts">${p.facts.map((f) => `<span class="${f.from === "NOT PROVEN" ? "rt-plan__bad" : ""}"><b>${E(f.name)}</b> ${E(f.value)} <small>${f.from === "NOT PROVEN" ? "not proven" : `from ${E(f.from)}`}</small></span>`).join("")}</div>` : ""}
      <div class="rt-plan__yes"><small>${c ? `Your yes covers ${list || "nothing extra"}.` : "Every step asks you."}</small>${c ? `<button type="button" class="rt-f__btn">Ask me each time again</button>` : ""}</div>`;
  }
  async function get(path, opt) { const r = await fetch(W.StrataHostBase + "/plan" + path, opt || {cache: "no-store"}); if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }
  async function poll() {
    clearTimeout(timer); let on = false;
    try { const d = await get("/status"); draw(d.plan); on = !!d.plan; } catch (e) { /* the host is restarting */ }
    if (!document.hidden) timer = setTimeout(poll, on ? 2000 : 5000);
  }
  box.addEventListener("click", async (e) => {
    if (!e.target.closest("button")) return;
    try { draw((await get("/takeback", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"})).plan); } catch (err) { if (typeof toast === "function") toast("warn", "Job plan", err.message); }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  poll();
})(window);
