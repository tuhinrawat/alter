// richtext-factcheck.js - M8: fact checks for Chat mode answers (local add-on). When a reply with checkable claims
// (prices, percentages, amounts, dates, medical / legal / financial statements) finishes, its question, answer and the
// sources Qwen read (web search results) go to a frontier judge (<Alter>\shell-tool\frontier.py); a badge under the reply
// shows the result and opens to every claim. Automatic on the Light and Full levels when "Fact-check chat answers" is on
// (Frontier panel); on the On demand level a button asks for it; never on Off. Older replies only show stored results.
"use strict";
(function (W) {
  if (typeof W.updateAssistant !== "function") return;
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const NUM = /(?:[$€£₹¥]\s?\d)|(?:\d[\d,.]*\s?(?:%|percent|million|billion|trillion|crore|lakh|mg|mcg|ml|kg|km|°C|°F|GB|MB|USD|INR|EUR|bps|pts))|(?:\b(?:19|20)\d{2}\b)|(?:\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b)|(?:\b\d+\.\d+\b)/g;
  const TOPIC = /\b(stock|shares?|share price|market cap|price|prices|revenue|earnings|profit|dividend|valuation|interest rate|inflation|gdp|tax|fund|crypto|bitcoin|dose|dosage|medication|drug|symptom|diagnos\w*|treatment|law|legal|statute|court|regulation|visa|salary|population|record)\b/i;
  function checkable(text) {
    if (!text || text.length < 120) return false;
    const prose = text.replace(/```[\s\S]*?```/g, "");
    if (prose.length < 100) return false;
    const n = (prose.match(NUM) || []).length;
    return n >= 3 || (n >= 1 && TOPIC.test(prose));
  }
  const idOf = (m) => (m && m.time ? "fc-" + m.time : null);
  const live = new WeakSet();               // replies that streamed in this page session (only those are checked by themselves)
  const results = new Map();
  let level = null, enabled = true;
  async function settings() {
    try { const d = await (await fetch(BASE + "/frontier/status", {cache: "no-store"})).json(); level = d.settings.level; enabled = d.settings.chat_checks !== false; }
    catch (e) { level = null; }
  }
  settings(); setInterval(settings, 30000);

  function questionFor(m) {
    const i = typeof messages !== "undefined" ? messages.indexOf(m) : -1;
    for (let k = i - 1; k >= 0; k--) if (messages[k].role === "user") return messages[k].text || "";
    return "";
  }
  function sourcesOf(m) {
    return (m.tools || []).filter((t) => t.result && t.state !== "skipped").map((t) => ({title: t.name || t.tool || "tool", text: String(t.result)})).slice(0, 8);
  }
  // a chat that has used the person's accounts or apps stays on this PC, also its later replies: they can repeat what was read
  const COMPUTER = /(^|__)(use_browser|use_apps|computer_result|find_files|change_files|morning_brief|read_long)$/;
  function usedComputer(m) {
    if (typeof messages === "undefined" || messages.indexOf(m) < 0) return true;                   // cannot tell: do not send
    return messages.some((x) => (x.tools || []).some((t) => COMPUTER.test(t.name || "") || COMPUTER.test(t.tool || "")));
  }
  const STAYS = "this chat has used your accounts or apps, so it stays on this PC";
  async function start(m, onDemand) {
    const id = idOf(m);
    if (usedComputer(m)) { results.set(id, {status: "not_run", reason: STAYS}); return redraw(m); }
    try {
      const r = await (await fetch(BASE + "/frontier/factcheck", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({id, question: questionFor(m), answer: m.text, sources: sourcesOf(m), on_demand: !!onDemand, computer: usedComputer(m)})})).json();
      results.set(id, r);
    } catch (e) { results.set(id, {status: "error", reason: "the Frontier agent is not reachable"}); }
    redraw(m); poll(m);
  }
  async function poll(m) {
    const id = idOf(m);
    for (let k = 0; k < 90; k++) {
      const r = results.get(id);
      if (!r || r.status !== "checking") return;
      await new Promise((res) => setTimeout(res, 2000));
      try { results.set(id, await (await fetch(BASE + "/frontier/factcheck?id=" + encodeURIComponent(id), {cache: "no-store"})).json()); } catch (e) {}
      redraw(m);
    }
  }
  async function load(m) {
    const id = idOf(m);
    if (results.has(id)) return;
    results.set(id, {status: "loading"});
    try { results.set(id, await (await fetch(BASE + "/frontier/factcheck?id=" + encodeURIComponent(id), {cache: "no-store"})).json()); }
    catch (e) { results.set(id, {status: "none"}); }
    redraw(m);
    if (results.get(id).status === "checking") poll(m);
  }
  const els = new Map();                    // fact-check id -> message element
  const VERD = {supported: ["ok", "verified"], contradicted: ["bad", "wrong"], outdated: ["warn", "outdated"], unsupported: ["off", "not in the sources"]};
  function redraw(m) {
    const id = idOf(m), el = els.get(id);
    if (!el || !el.isConnected) return;
    let box = el.querySelector(":scope > .rt-fc");
    const r = results.get(id) || {status: "none"};
    const wantButton = r.status === "none" && level === "on_demand" && checkable(m.text);
    if (r.status === "none" || r.status === "loading" || r.status === "off") {
      if (wantButton) {
        if (!box) { box = document.createElement("div"); box.className = "rt-fc"; el.querySelector(".st-msg__meta").before(box); }
        box.innerHTML = `<button type="button" class="rt-fc__ask" data-fc-ask>◍ Fact-check this answer</button>`;
      } else if (box) box.remove();
      return;
    }
    if (!box) { box = document.createElement("div"); box.className = "rt-fc"; el.querySelector(".st-msg__meta").before(box); }
    const open = box.dataset.open === "1";
    if (r.status === "checking") { box.className = "rt-fc rt-fc--live"; box.innerHTML = `<span class="rt-fc__dot"></span> Checking the facts against Qwen's sources…`; return; }
    if (r.status !== "done") { box.className = "rt-fc rt-fc--off"; box.innerHTML = `◍ Not fact-checked: ${E(r.reason || r.status)}`; return; }
    const c = r.claims || [], n = (v) => c.filter((x) => x.verdict === v).length;
    const ch = r.challenge || {};
    const weak = ch.conclusion === "partly" || ch.conclusion === "fails";
    const bad = n("contradicted") + n("outdated") + (weak ? 1 : 0);
    const parts = [`✓ ${n("supported")} verified`];
    if (n("contradicted")) parts.push(`${n("contradicted")} wrong`);
    if (n("outdated")) parts.push(`${n("outdated")} outdated`);
    if (n("unsupported")) parts.push(`${n("unsupported")} not in the sources`);
    if (ch.conclusion) parts.push(ch.conclusion === "holds" ? "conclusion holds" : ch.conclusion === "partly" ? "conclusion partly holds" : "conclusion fails");
    box.className = "rt-fc " + (bad ? "rt-fc--warn" : "rt-fc--ok");
    box.innerHTML = `<button type="button" class="rt-fc__head" data-fc-toggle aria-expanded="${open}"><b>◍ Fact check</b> ${E(parts.join(" · "))} <span>${open ? "▾" : "▴"}</span></button>
      <div class="rt-fc__body"${open ? "" : " hidden"}>
        ${ch.conclusion ? `<div class="rt-fc__chal"><b>Challenge</b> - the conclusion ${E({holds: "holds", partly: "partly holds", fails: "does not hold"}[ch.conclusion] || ch.conclusion)}${ch.why ? `: ${E(ch.why)}` : ""}
          ${(ch.assumptions || []).length ? `<div><i>Would be wrong if:</i> ${ch.assumptions.map(E).join("; ")}</div>` : ""}
          ${ch.counterexample ? `<div><i>Counterexample:</i> ${E(ch.counterexample)}</div>` : ""}
          ${ch.gap ? `<div><i>Missing evidence:</i> ${E(ch.gap)}</div>` : ""}</div>` : (r.summary ? `<div class="rt-fc__sum">${E(r.summary)}</div>` : "")}
        ${c.map((x) => { const [k, l] = VERD[x.verdict] || ["off", x.verdict]; return `<div class="rt-fc__claim"><span class="rt-fc__v rt-fc__v--${k}">${E(l)}</span>
          <div><div>${E(x.claim)}</div>${x.correction && x.verdict !== "supported" ? `<div class="rt-fc__fix">Correct: ${E(x.correction)}</div>` : ""}
          ${x.source ? `<div class="rt-fc__src">${E(x.source)}</div>` : ""}${x.note ? `<div class="rt-fc__src">${E(x.note)}</div>` : ""}</div></div>`; }).join("")}
        <div class="rt-fc__foot">${E((r.model || "").split("/").pop())} · ${r.sources || 0} source(s)${r.mode === "compact" ? " (relevant passages only)" : ""} · $${(r.cost || 0).toFixed(4)}
          ${r.sent ? `<button type="button" class="rt-code__btn" data-fc-sent="${E(r.sent)}">See exactly what was sent</button>` : ""}
          ${bad ? `<button type="button" class="rt-code__btn" data-fc-fix>Ask Qwen to correct it</button>` : ""}</div>
      </div>`;
  }
  const orig = W.updateAssistant;
  W.updateAssistant = function (el, m, streaming) {
    const out = orig.apply(this, arguments);
    try {
      const id = idOf(m);
      if (!id || m.error) return out;
      els.set(id, el);
      el.dataset.fcId = id;
      if (streaming) { live.add(m); return out; }
      const known = results.get(id);
      const auto = live.has(m) && checkable(m.text) && enabled && (level === "light" || level === "full");
      // a reply is drawn once (empty) before it streams; a stored-result lookup then says "none" - that must not stop the check
      if (auto && (!known || known.status === "none" || known.status === "loading")) { results.set(id, {status: "checking"}); redraw(m); start(m, false); }
      else if (known && known.status !== "loading") redraw(m);
      else load(m);
    } catch (e) { console.warn("fact check:", e); }
    return out;
  };
  document.getElementById("chat")?.addEventListener("click", (e) => {
    const el = e.target.closest(".st-msg"); if (!el || !el.dataset.fcId) return;
    const id = el.dataset.fcId, m = (typeof messages !== "undefined" ? messages : []).find((x) => idOf(x) === id);
    if (!m) return;
    if (e.target.closest("[data-fc-toggle]")) { const box = el.querySelector(".rt-fc"); box.dataset.open = box.dataset.open === "1" ? "0" : "1"; redraw(m); }
    else if (e.target.closest("[data-fc-ask]")) { results.set(id, {status: "checking"}); redraw(m); start(m, true); }
    else if (e.target.closest("[data-fc-sent]")) { if (W.StrataFrontier) W.StrataFrontier.openSent(e.target.closest("[data-fc-sent]").dataset.fcSent); }
    else if (e.target.closest("[data-fc-fix]")) {
      const r = results.get(id), wrong = (r.claims || []).filter((x) => x.verdict === "contradicted" || x.verdict === "outdated" || x.verdict === "unsupported");
      const box = document.querySelector("#composer textarea");
      if (!box) return;
      const ch = r.challenge || {};
      box.value = "A fact check of your last answer found these problems:\n" + wrong.map((x) => `- "${x.claim}"` + (x.correction ? ` should be: ${x.correction}` : "") + (x.source ? ` (source: ${x.source})` : "")).join("\n") +
        (ch.conclusion === "partly" || ch.conclusion === "fails" ? `\nThe reviewer says your conclusion ${ch.conclusion === "fails" ? "does not hold" : "only partly holds"}: ${ch.why || ""}` +
          (ch.counterexample ? `\nCounterexample: ${ch.counterexample}` : "") + (ch.gap ? `\nMissing evidence: ${ch.gap}` : "") : "") +
        "\nPlease correct your answer. If you can, check the current figures again with a web search.";
      if (r.case) fetch(W.StrataHostBase + "/frontier/case-outcome", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({case: r.case, outcome: "fixed"})}).catch(() => {});
      box.dispatchEvent(new Event("input", {bubbles: true}));
      document.getElementById("composer").requestSubmit();
    }
  });
  W.StrataFactCheck = {checkable};
  // replies already on screen were drawn before this script loaded: draw them again once so their stored checks show
  settings().then(() => { if (typeof renderChat === "function" && !(typeof busy !== "undefined" && busy)) renderChat(); });
})(window);
