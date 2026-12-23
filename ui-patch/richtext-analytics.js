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
  const MODE = {chat: "Chat", code: "Code", computer: "Computer"};
  const DRAFT = {instruction: "Instruction draft", lesson: "Lesson draft", investigation: "Investigate"};
  let days = 7, data, loading = 0, reading = false, reviewVersion = 0;
  let detailTrigger = null, detailVersion = 0, recommendations = [], refreshTimer;
  const panel = W.StrataSidebar.register({id: "analytics", icon: "📊", title: "Analytics", mount(el) {
    el.innerHTML = `<div class="rt-an">
      <div data-an-overview>
        <div class="rt-an__toolbar">
          <div class="rt-an__bar" role="group" aria-label="Period">${[1, 7, 30, 90].map((d) => `<button type="button" class="rt-f__btn" data-days="${d}" aria-pressed="${d === days}">${d === 1 ? "Today" : d + " days"}</button>`).join("")}</div>
          <button type="button" class="rt-f__btn" data-an-refresh>Refresh</button>
        </div>
        <div data-an-out></div>
      </div>
      <div data-an-request hidden></div>
    </div>`;
    el.addEventListener("click", onClick);
  }, show() {
    if (!data) load();
    clearInterval(refreshTimer);
    refreshTimer = setInterval(() => { if (canRefresh()) load(true); }, 15000);
  }, hide() {
    clearInterval(refreshTimer);
    closeRequest(false);
  }});
  const $ = (s) => panel.el.querySelector(s);

  async function get(path, post = false) {
    const r = await fetch(W.StrataHostBase + "/metrics" + path, post ?
      {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"} : {cache: "no-store"});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }

  function canRefresh() {
    return data && !document.hidden && W.StrataSidebar.isOpen("analytics") && !detailTrigger && !reading &&
      !$("[data-an-review-status]")?.textContent && !panel.el.contains(document.activeElement) && !panel.el.querySelector("details[open]");
  }

  async function load(quiet = false) {
    const ticket = ++loading;
    if (!quiet) {
      reviewVersion++;
      data = null;
      recommendations = [];
      panel.el.querySelectorAll("[data-days]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.days === days)));
      $("[data-an-out]").innerHTML = '<p class="rt-f__note" role="status">Loading analytics…</p>';
    }
    try {
      const result = await get(`/summary?days=${days}`);
      if (ticket !== loading || (quiet && !canRefresh())) return;
      data = result;
      draw();
    } catch (err) {
      if (ticket === loading && !quiet) $("[data-an-out]").innerHTML = `<p role="status">Could not load analytics. ${E(err.message)}</p>`;
    }
  }

  function tiles(d) {
    const fin = d.finished || 0, good = (d.outcomes.checked || 0) + (d.outcomes.done || 0) + (d.outcomes.plain || 0);
    const t = [["Requests", d.requests, Object.entries(d.by_via).map(([k, v]) => `${v} ${MODE[k] || k}`).join(" · ")],
      ["Finished well", fin ? Math.round(100 * good / fin) + "%" : "–", `${good} of ${fin} finished`],
      ["Median duration", secs(d.median_s), "per finished request"]];
    return `<div class="rt-an__tiles">${t.map(([k, v, caption]) => `<div class="rt-an__tile"><small>${E(k)}</small><b>${E(v)}</b><small>${E(caption)}</small></div>`).join("")}</div>`;
  }

  function reviewCard() {
    return `<section class="rt-an__review">
      <div class="rt-an__toolbar"><div><h3>Review this period with Qwen</h3>
        <small>Qwen reads the summary on this PC. You decide which drafts to use.</small></div>
        <button type="button" class="rt-f__btn rt-f__btn--main" data-an-read${reading ? " disabled" : ""}>Read with AI</button></div>
      <p class="rt-f__note" data-an-review-status role="status"></p>
      <div data-an-suggestions></div>
    </section>`;
  }

  async function review() {
    if (reading || !data?.requests) return;
    const version = reviewVersion;
    reading = true;
    $("[data-an-read]").disabled = true;
    $("[data-an-review-status]").textContent = "Reading this period with Qwen…";
    $("[data-an-suggestions]").replaceChildren();
    recommendations = [];
    try {
      const {suggestions} = await get(`/review?days=${days}`, true);
      if (version !== reviewVersion) return;
      recommendations = suggestions;
      $("[data-an-review-status]").textContent = suggestions.length ? "Suggested next steps" : "Qwen found too little evidence to recommend a change.";
      $("[data-an-suggestions]").innerHTML = suggestions.map((x, i) => `<article class="rt-an__suggestion">
        <b>${E(DRAFT[x.kind])}</b><p>${E(x.text)}</p><small>${E(x.reason)}</small>
        ${x.kind !== "investigation" ? `<button type="button" class="rt-f__btn" data-an-copy="${i}">Copy draft</button>` : ""}
      </article>`).join("");
    } catch (err) {
      if (version === reviewVersion) $("[data-an-review-status]").textContent = `Could not review this period. ${err.message}`;
    } finally {
      reading = false;
      const button = $("[data-an-read]");
      if (button) button.disabled = false;
    }
  }

  function stages(d) {                                          // one series, one colour: the bars only show how much
    const rows = Object.entries(d.stages).filter(([, v]) => v > 0), most = Math.max(1, ...rows.map(([, v]) => v)), all = rows.reduce((a, [, v]) => a + v, 0);
    if (!rows.length) return "";
    return `<div class="rt-sb__sec">Where the time goes</div><div class="rt-an__bars" role="table" aria-label="Time by stage">${rows.map(([k, v]) =>
      `<div class="rt-an__row" role="row" title="${E(k)}: ${E(secs(v))}, ${Math.round(100 * v / all)}% of the measured time"><span role="rowheader">${E(k)}</span><span class="rt-an__track" aria-hidden="true"><span style="width:${Math.max(1.5, 100 * v / most)}%"></span></span><span role="cell">${E(secs(v))} <small>${Math.round(100 * v / all)}%</small></span></div>`).join("")}</div>
      <div class="rt-f__note">Engine-log estimates exclude overlapping Alter requests${d.engine_shared ? ` (${d.engine_shared} shared requests)` : ""}. Tool, approval, and verification times can overlap.</div>`;
  }
  function problems(d) {
    const rows = d.problems.map((p, index) => {
      const examples = p.examples || p.rids.map((rid) => d.recent.find((r) => r.rid === rid) || {rid});
      return `<article class="rt-an__issue${index === 0 ? " rt-an__issue--lead" : ""}">
        <h4>${E(p.title)}</h4><p>${E(p.advice)}</p>
        ${examples.length ? `<details class="rt-an__more"><summary>Request examples (${examples.length})</summary>
          ${requestList(examples)}</details>` : ""}
      </article>`;
    });
    return `<section class="rt-an__section"><h3>What to look at</h3>
      ${rows.length ? rows.slice(0, 3).join("") : '<p class="rt-f__note">No recurring problems detected in this period.</p>'}
      ${rows.length > 3 ? `<details class="rt-an__more"><summary>More findings (${rows.length - 3})</summary>${rows.slice(3).join("")}</details>` : ""}
    </section>`;
  }
  function tools(d) {
    if (!d.tools.length) return "";
    return `<details class="rt-an__more"><summary>Tools (${d.tools.length})</summary><table class="rt-an__table"><thead><tr><th scope="col">Tool</th><th scope="col">Used</th><th scope="col">Not right</th><th scope="col">Time</th></tr></thead><tbody>${d.tools.map((t) =>
      `<tr><th scope="row">${E(t.name)}</th><td>${t.uses}</td><td>${t.failed ? `<span class="rt-int__pill rt-int__pill--warn">${t.failed}</span>` : "0"}</td><td>${E(secs(t.secs))}</td></tr>`).join("")}</tbody></table></details>`;
  }
  function requestList(rows) {
    return `<ul class="rt-an__list">${rows.map((r) => `<li><button type="button" class="rt-an__req" data-rid="${E(r.rid)}">
      <span>${r.at ? `${E(MODE[r.via] || r.via || "Request")} · ${E(when(r.at))}` : "View recorded request"}</span>
      ${r.outcome ? pill(r.outcome) : ""}${r.secs != null ? `<small>${E(secs(r.secs))}</small>` : ""}
    </button></li>`).join("")}</ul>`;
  }

  async function openRequest(button) {
    detailTrigger = button;
    const ticket = ++detailVersion;
    const box = $("[data-an-request]");
    box.innerHTML = `<button type="button" class="rt-f__btn" data-an-back>← Back to Analytics</button>
      <h3 tabindex="-1" data-an-detail-title>Request details</h3><div data-an-detail aria-live="polite">Loading request…</div>`;
    box.hidden = false;
    $("[data-an-overview]").hidden = true;
    $("[data-an-detail-title]").focus();
    box.closest(".rt-sb__body")?.scrollTo({top: 0});
    try {
      const rid = button.dataset.rid;
      const r = data?.recent.find((entry) => entry.rid === rid) || await get(`/request?id=${encodeURIComponent(rid)}`);
      if (ticket !== detailVersion) return;
      $("[data-an-detail]").innerHTML = `<div class="rt-an__request-meta">
        <b>${E(MODE[r.via] || r.via || "Request")} · ${E(when(r.at))}</b>${pill(r.outcome)}<small>${E(secs(r.secs))}</small>
      </div>` + detail(r);
    } catch (err) {
      if (ticket === detailVersion) $("[data-an-detail]").textContent = `Could not open this request. ${err.message}`;
    }
  }

  function closeRequest(restoreFocus) {
    if (!detailTrigger) return;
    const button = detailTrigger;
    detailTrigger = null;
    detailVersion++;
    $("[data-an-request]").hidden = true;
    $("[data-an-overview]").hidden = false;
    if (restoreFocus) button.focus();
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
    const output = $("[data-an-out]");
    W.StrataSidebar.badge("analytics", d.problems.length);
    if (!d.requests) {
      output.innerHTML = '<p class="rt-f__note">No requests recorded in this period.</p>';
      return;
    }
    const operations = `<details class="rt-an__more rt-an__section"><summary>Time, approvals and cost</summary>
      <p class="rt-f__note">${d.cards.shown} approvals shown · ${d.cards.covered_by_plan} covered by a plan ·
      ${d.cards.auto_approved || 0} auto-approved · ${d.cards.declined} declined · $${d.cost.toFixed(2)} frontier cost</p>
      ${stages(d)}${tools(d)}</details>`;
    output.innerHTML = tiles(d) + reviewCard() + problems(d) + operations +
      `<details class="rt-an__more rt-an__section"><summary>Recent requests (${d.recent.length})</summary>
        ${requestList(d.recent)}</details><p class="rt-f__note">Request measurements are stored on this PC for 90 days.</p>`;
  }

  async function onClick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-an-refresh")) return load();
    if (b.dataset.days && +b.dataset.days !== days) { days = +b.dataset.days; return load(); }
    if (b.dataset.rid) return openRequest(b);
    if (b.hasAttribute("data-an-back")) return closeRequest(true);
    if (b.hasAttribute("data-an-read")) return review();
    if (b.dataset.anCopy != null) {
      const message = $("[data-an-review-status]");
      try {
        await navigator.clipboard.writeText(recommendations[+b.dataset.anCopy].text);
        message.textContent = "Draft copied.";
      } catch (err) {
        message.textContent = "Clipboard unavailable. Select the draft text to copy it.";
      }
    }
  }
})(window);
