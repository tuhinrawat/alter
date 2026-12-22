/* richtext-analytics.js - the Analytics panel: what requests went through, where their time went, and problems that come back.
   Everything comes from the host (/metrics/...), which keeps measurements only, never what was written. */
(function (W) {
  if (!W.StrataSidebar || !W.StrataHostBase) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const secs = (s) => s == null ? "–" : s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${(s / 3600).toFixed(1)} h`;
  const preciseSecs = (s) => s == null ? "–" : `${s.toFixed(2)} s`;
  const gib = (bytes) => `${(bytes / 1073741824).toFixed(2)} GiB`;
  const when = (t) => new Date(t * 1000).toLocaleString(undefined, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  const OUT = {checked: ["ok", "✓ Done and checked"], done: ["ok", "✓ Done"], plain: ["dim", "Answered"], needs_you: ["warn", "! Needs you"], stopped: ["dim", "Stopped"], gave_up: ["warn", "! Gave up"], limit: ["bad", "✗ Step limit"], error: ["bad", "✗ Error"], running: ["wait", "… Running"]};
  const pill = (o) => { const p = OUT[o] || ["dim", o]; return `<span class="rt-int__pill rt-int__pill--${p[0]}">${E(p[1])}</span>`; };
  const STEP = {tool: "Tool", card: "Approval", check: "Check", task: "Helper task", plan: "Job plan", queue: "Wait for computer tool", inference_queue: "Code inference queue", step_wait: "Wait for Qwen"};
  const PHASE = {tool: "Tool time", card: "Approval wait", queue: "Computer tool queue", check: "Verification", inference_queue: "Code inference queue"};
  let days = 7, data = null, open = "", timer = null;
  const panel = W.StrataSidebar.register({id: "analytics", icon: "📊", title: "Analytics", mount(el) {
    el.innerHTML = `<div class="rt-an">
      <div class="rt-f__note">What your requests went through, measured on this PC. Only measurements are kept, never what was written, for 90 days.</div>
      <div class="rt-an__bar" role="group" aria-label="Period">${[1, 7, 30, 90].map((d) => `<button type="button" class="rt-f__btn" data-days="${d}" aria-pressed="${d === days}">${d === 1 ? "Today" : d + " days"}</button>`).join("")}</div>
      <div data-an-out aria-live="polite"><div class="rt-f__note">Loading…</div></div></div>`;
    el.addEventListener("click", onClick);
  }, show() { load(); }});
  const $ = (s) => panel.el.querySelector(s);

  async function get(path) { const r = await fetch(W.StrataHostBase + "/metrics" + path, {cache: "no-store"}); const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`); return d; }
  async function load() {
    clearTimeout(timer);
    try { data = await get(`/summary?days=${days}`); draw(); } catch (e) { $("[data-an-out]").innerHTML = `<div class="rt-f__note">The host is not answering (${E(e.message)}).</div>`; }
    if (W.StrataSidebar.isOpen("analytics") && !document.hidden) timer = setTimeout(load, 15000);
  }
  function tiles(d) {
    const fin = d.finished || 0, good = (d.outcomes.checked || 0) + (d.outcomes.done || 0) + (d.outcomes.plain || 0);
    const t = [["Requests", d.requests, Object.entries(d.by_via).map(([k, v]) => `${v} ${k}`).join(", ")], ["Finished well", fin ? Math.round(100 * good / fin) + "%" : "–", `${good} of ${fin}`],
      ["Middle time", secs(d.median_s), "per request"], ["Approval cards", d.cards.shown, `${d.cards.covered_by_plan} covered by a plan, ${d.cards.auto_approved || 0} auto-approved, ${d.cards.declined} declined`], ["Claude cost", "$" + d.cost.toFixed(2), "from your API budget"]];
    return `<div class="rt-an__tiles">${t.map(([k, v, s]) => `<div class="rt-an__tile"><small>${E(k)}</small><b>${E(v)}</b><small>${E(s)}</small></div>`).join("")}</div>`;
  }
  function stages(d) {                                          // one series, one colour: the bars only show how much
    const rows = Object.entries(d.stages).filter(([, v]) => v > 0), most = Math.max(1, ...rows.map(([, v]) => v)), all = rows.reduce((a, [, v]) => a + v, 0);
    if (!rows.length) return "";
    return `<div class="rt-sb__sec">Where the time goes</div><div class="rt-an__bars" role="table" aria-label="Time by stage">${rows.map(([k, v]) =>
      `<div class="rt-an__row" role="row" title="${E(k)}: ${E(secs(v))}, ${Math.round(100 * v / all)}% of the measured time"><span role="rowheader">${E(k)}</span><span class="rt-an__track" aria-hidden="true"><span style="width:${Math.max(1.5, 100 * v / most)}%"></span></span><span role="cell">${E(secs(v))} <small>${Math.round(100 * v / all)}%</small></span></div>`).join("")}</div>
      <div class="rt-f__note">Engine-log estimates exclude overlapping Alter requests${d.engine_shared ? ` (${d.engine_shared} shared requests)` : ""}. Tool, approval, and verification times can overlap.</div>`;
  }
  function problems(d) {
    if (!d.problems.length) return `<div class="rt-sb__sec">Problems</div><div class="rt-f__note">Nothing comes back again and again in this period.</div>`;
    return `<div class="rt-sb__sec">Problems that come back</div><ul class="rt-an__probs">${d.problems.map((p) => `<li><b>⚠ ${E(p.title)}</b><small>${E(p.advice)}</small>
      <div class="rt-an__links">${p.rids.map((r, n) => `<button type="button" class="rt-f__btn" data-rid="${E(r)}">Request ${n + 1}</button>`).join("")}</div></li>`).join("")}</ul>`;
  }
  function tools(d) {
    if (!d.tools.length) return "";
    return `<details class="rt-an__more"><summary>Tools (${d.tools.length})</summary><table class="rt-an__table"><thead><tr><th scope="col">Tool</th><th scope="col">Used</th><th scope="col">Not right</th><th scope="col">Time</th></tr></thead><tbody>${d.tools.map((t) =>
      `<tr><th scope="row">${E(t.name)}</th><td>${t.uses}</td><td>${t.failed ? `<span class="rt-int__pill rt-int__pill--warn">${t.failed}</span>` : "0"}</td><td>${E(secs(t.secs))}</td></tr>`).join("")}</tbody></table></details>`;
  }
  function list(d) {
    if (!d.recent.length) return `<div class="rt-sb__sec">Requests</div><div class="rt-f__note">No requests recorded yet in this period. Recording began when this panel was installed.</div>`;
    return `<div class="rt-sb__sec">Requests</div><ul class="rt-an__list">${d.recent.map((r) => {
      const c = r.steps.filter((s) => s.e === "card").length, t = r.steps.filter((s) => s.e === "tool" || s.e === "task").length;
      return `<li><button type="button" class="rt-an__req" data-rid="${E(r.rid)}" aria-expanded="${open === r.rid}"><span>${E(when(r.at))} · ${E(r.via)}</span>${pill(r.outcome)}<small>${E(secs(r.secs))} · ${t} tool steps · ${c} cards${r.model?.calls ? ` · Qwen wrote ${E(secs(r.model.write_s))}` : ""}${r.cost ? ` · $${r.cost.toFixed(3)}` : ""}</small></button>${open === r.rid ? detail(r) : ""}</li>`; }).join("")}</ul>`;
  }
  function detail(r) {
    const m = r.model;
    const code = r.code;
    const wait = code?.step_wait;
    const budget = code?.context;
    const memory = code?.memory;
    const codeDetails = code ? `P02 ${code.stable_prefix ? "on" : "off"} · M01 ${code.bounded_observations ? "on" : "off"}${code.active_s != null ? ` · ${preciseSecs(code.active_s)} excluding approval wait` : ""}${code.tests_passed ? " · tests passed" : ""}` : "";
    const waits = wait ? `Between Code steps · median ${preciseSecs(wait.median_s)} · p90 ${preciseSecs(wait.p90_s)} · ${wait.count} measured` : "";
    const context = budget ? `Latest prompt · ${budget.estimated_input.toLocaleString()} estimated input · ${budget.engine_input == null ? "engine input unavailable for this turn" : `${budget.engine_input.toLocaleString()} engine-reported input`} · ${budget.reply_reserve.toLocaleString()} reserved for reply · ${budget.peak_estimated_input.toLocaleString()} peak estimated input` : "";
    const peaks = memory ? [memory.ram_samples ? `RAM ${gib(memory.peak_ram_bytes)} (${memory.ram_samples} samples)` : "RAM unavailable",
      memory.vram_samples ? `VRAM ${gib(memory.peak_vram_bytes)} (${memory.vram_samples} samples)` : "VRAM unavailable"].join(" · ") : "";
    const phase = Object.entries(r.phases || {}).map(([k, v]) => `${PHASE[k] || k} ${secs(v)}`).join(" · ");
    const engine = m?.engine_scope === "shared" ? "Engine totals omitted because Alter requests overlapped."
      : m?.engine_scope === "unavailable" ? "Engine counters were unavailable."
      : m?.calls ? `Engine estimates: ${m.calls} calls · ${m.read_tokens ?? "–"} new and ${m.reused_tokens ?? "–"} reused input tokens · reading ${secs(m.read_s)} · writing ${secs(m.write_s)} (${m.written_tokens} tokens)${m.rereads ? ` · read again from the start ${m.rereads}× (${secs(m.reread_s)})` : ""}.` : "";
    return `<div class="rt-an__detail">${codeDetails ? `<div class="rt-f__note">${E(codeDetails)}</div>` : ""}${waits ? `<div class="rt-f__note">${E(waits)}</div>` : ""}${context ? `<div class="rt-f__note">${E(context)}</div>` : ""}${peaks ? `<div class="rt-f__note">Sampled system peaks during request · ${E(peaks)}</div>` : ""}${engine ? `<div class="rt-f__note">${E(engine)}</div>` : ""}${m?.visual_calls ? `<div class="rt-f__note">Computer vision calls: ${E(m.visual_calls)}</div>` : ""}${phase ? `<div class="rt-f__note">${E(phase)}</div>` : ""}
      <ol class="rt-an__steps">${r.steps.map((s) => { const bad = s.result && !["done"].includes(s.result) || s.ok === false || ["deny", "timeout"].includes(s.decision) || (s.found || 0) > 0;
        const what = s.e === "card" ? `${s.covered === "auto" ? "approved automatically" : s.covered ? "covered by the plan" : s.decision}${s.app ? " · " + s.app : ""}` : s.e === "check" ? `${s.name.replace("_", " ")}: ${s.found ? `found ${s.found} (${(s.kinds || []).join(", ").replace(/_/g, " ")})` : s.ok === false ? "not finished yet" : "nothing to correct"}`
          : s.e === "task" ? `${s.name} · ${s.ok ? (s.verified ? "done, checked" : "done, not confirmed") : s.held ? "held back by the plan" : "not done"}` : s.e === "queue" ? s.name : s.e === "inference_queue" ? `${s.lane || "Code"}${s.memory_wait_s ? ` · ${preciseSecs(s.memory_wait_s)} held for memory` : ""}` : s.e === "step_wait" ? "From tool completion to first model output" : `${s.result || (s.ok ? "ok" : "not ok")}`;
        return `<li class="${bad ? "rt-an__bad" : ""}"><small>+${E(secs(s.after))}</small> <b>${E(STEP[s.e] || s.e)}</b> ${E(s.e === "tool" ? s.name : "")} ${bad ? "⚠ " : ""}${E(what)}${s.secs != null ? ` <small>${E(s.e === "step_wait" ? preciseSecs(s.secs) : secs(s.secs))}</small>` : ""}</li>`; }).join("") || "<li>No steps recorded.</li>"}</ol></div>`;
  }
  function draw() {
    const d = data;
    $("[data-an-out]").innerHTML = tiles(d) + problems(d) + stages(d) + tools(d) + list(d);
    panel.el.querySelectorAll("[data-days]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.days === days)));
    W.StrataSidebar.badge("analytics", d.problems.length);
  }
  async function onClick(e) {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.days) { days = +b.dataset.days; return load(); }
    if (b.dataset.rid) {
      const rid = b.dataset.rid; open = open === rid ? "" : rid;
      if (open && data && !data.recent.some((r) => r.rid === rid)) { try { data.recent.unshift(await get(`/request?id=${encodeURIComponent(rid)}`)); } catch (err) { open = ""; } }
      draw(); const el = panel.el.querySelector(`.rt-an__req[data-rid="${CSS.escape(open)}"]`); if (el) el.scrollIntoView({block: "nearest"});
    }
  }
})(window);
