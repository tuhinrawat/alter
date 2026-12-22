/* richtext-context.js - how full this chat is, and what happens before it is full (as Claude and ChatGPT show it).

   The meter: next to the message box, "38K / 1M". Counted from what this chat sends to Qwen; after each reply it is set right by the engine's
   own count of the prompt it read (one slot: the last request is this chat's). Amber from 70 %, red from 90 %.
   Old tool output: in a chat whose tool results add up to a lot, results more than a few questions back go to Qwen cut down to their start and
   end. It is done in steps of 5 questions, so most of the time what Qwen already read stays the same and is not read again.
   Summary: when the chat passes 70 % of the context, the older part (all but the last 4 questions) is summarised once by Qwen, and from then on
   Qwen gets the summary in place of that part. The chat on screen stays whole; a line marks where the summary begins.
   Summaries are kept in this browser (localStorage), one per chat. */
(function (W) {
  if (typeof apiMessages !== "function") return;
  const KEEP_TURNS = 3, STEP = 5, BIG = 40000, HEAD = 1000, TAIL = 200;          // old tool output
  const SUM_TOKENS = 256000, SUM_SHARE = 0.70, SUM_KEEP = 4;                       // summaries: at 256K (what Qwen was trained on), or 70% of a smaller window
  const AMBER = 0.80, RED = 1.0;                                                    // of that point
  const limit = () => Math.min(SUM_TOKENS, Math.round(ctxSize * SUM_SHARE));
  const KEY = "alter.ctx.";
  const chatKey = () => { try { return typeof chatId !== "undefined" && chatId ? String(chatId) : "one"; } catch (e) { return "one"; } };
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(KEY + k + "." + chatKey())) || d; } catch (e) { return d; } };
  const store = (k, v) => { try { localStorage.setItem(KEY + k + "." + chatKey(), JSON.stringify(v)); } catch (e) { /* storage full or blocked */ } };
  const msgs = () => (typeof messages !== "undefined" && Array.isArray(messages) ? messages : []);
  const isBusy = () => { try { return typeof busy !== "undefined" && !!busy; } catch (e) { return false; } };
  let ctxSize = 0, summarising = false;

  // ------------------------------------------------------------------ old tool output, cut down
  function trimOld(out) {
    const users = out.map((m, i) => (m.role === "user" ? i : -1)).filter((i) => i >= 0);
    const toolChars = out.reduce((s, m) => s + (m.role === "tool" ? (typeof m.content === "string" ? m.content.length : JSON.stringify(m.content).length) : 0), 0);
    let cutTurn = Math.floor((users.length - KEEP_TURNS) / STEP) * STEP;           // moves only every STEP questions, so the start stays the same
    if (cutTurn <= 0 || toolChars < BIG) return out;
    const before = users[cutTurn];
    return out.map((m, i) => {
      if (i >= before || m.role !== "tool") return m;
      const text = typeof m.content === "string" ? m.content : (Array.isArray(m.content) ? m.content.filter((p) => p.type === "text").map((p) => p.text).join("\n") : "");
      if (text.length <= HEAD + TAIL + 300 && typeof m.content === "string") return m;
      const short = text.length <= HEAD + TAIL + 300 ? text
        : text.slice(0, HEAD) + `\n[... ${text.length - HEAD - TAIL} characters of this older tool result left out to keep the chat light; run the tool again if they are needed ...]\n` + text.slice(-TAIL);
      return {...m, content: short};
    });
  }

  // ------------------------------------------------------------------ the summary of the older part
  function summaryFor() {
    const s = load("sum", null), all = msgs();
    if (!s || !s.text) return null;
    const at = all.findIndex((m) => m.role === "user" && m.time === s.time && (m.text || "").slice(0, 80) === s.head);
    return at > 0 ? {text: s.text, at} : null;
  }
  const prev = W.apiMessages;
  W.apiMessages = function () {
    const sum = summaryFor();
    let out;
    if (sum) {
      const all = messages;
      try { messages = all.slice(sum.at); out = prev.apply(this, arguments); } finally { messages = all; }
      const note = "The earlier part of this conversation, summarised (the person still sees it in full; you only have this summary of it):\n<<<\n" + sum.text + "\n>>>";
      if (out[0] && out[0].role === "system") out[0] = {...out[0], content: out[0].content + "\n\n" + note};
      else out.unshift({role: "system", content: note});
    } else out = prev.apply(this, arguments);
    return trimOld(out);
  };

  async function summarise() {
    const all = msgs(), users = all.map((m, i) => (m.role === "user" ? i : -1)).filter((i) => i >= 0);
    if (users.length <= SUM_KEEP + 1) return;
    const at = users[users.length - SUM_KEEP], old = summaryFor();
    if (old && old.at >= at) return;
    summarising = true; draw();
    try {
      const outAll = W.apiMessages();                                               // what Qwen got last time, so the engine reuses what it read
      const firstKept = outAll.findIndex((m, i) => i > 0 && m.role === "user" && typeof m.content === "string" && m.content === (all[at].text || "")) ;
      const prefix = firstKept > 0 ? outAll.slice(0, firstKept) : outAll.slice(0, -SUM_KEEP * 2);
      const r = await fetch("v1/chat/completions", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
        messages: [...prefix, {role: "user", content: "Write a summary of the conversation above so that it can replace it from now on. Keep: what I asked for and decided, every fact, number, name, " +
          "file path, link and result that a later answer may need, what was done and what is still open. Leave out greetings and tool output that is no longer needed. " +
          "Plain notes under short headings, at most 1500 words. Write only the summary."}],
        stream: false, max_tokens: 4000, reasoning_effort: "low", temperature: 0.2})});
      const d = await r.json();
      const text = d && d.choices && d.choices[0] && d.choices[0].message && (d.choices[0].message.content || "").trim();
      if (!r.ok || !text) throw new Error((d && d.error && (d.error.message || d.error)) || `HTTP ${r.status}`);
      store("sum", {text, time: all[at].time, head: (all[at].text || "").slice(0, 80), made: Date.now()});
      if (typeof toast === "function") toast("ok", "Chat summarised", "The older part of this chat is summarised for Qwen; you still see all of it.");
    } catch (e) {
      if (typeof toast === "function") toast("warn", "Could not summarise this chat", String(e.message || e).slice(0, 200));
    } finally { summarising = false; marks(); measure(); }
  }

  // ------------------------------------------------------------------ the meter
  const el = document.createElement("button"); el.type = "button"; el.className = "rt-ctx"; el.hidden = true;
  const detail = document.createElement("div"); detail.className = "rt-ctx__detail"; detail.id = "alter-code-context"; detail.hidden = true;
  const inCode = () => W.StrataCode?.mode() === "code";
  const fmtK = (n) => n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M" : n >= 1000 ? Math.round(n / 1000) + "K" : String(n);
  let used = 0;
  function closeDetail() { detail.hidden = true; el.setAttribute("aria-expanded", "false"); }
  el.addEventListener("click", () => {
    if (!inCode() || !W.StrataCode.budget?.()) return;
    detail.hidden = !detail.hidden;
    el.setAttribute("aria-expanded", String(!detail.hidden));
    if (!detail.hidden) draw();
  });
  document.addEventListener("click", (event) => {
    if (!el.contains(event.target) && !detail.contains(event.target)) closeDetail();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !detail.hidden) { closeDetail(); el.focus(); }
  });
  function sizeNow() {
    let chars = 0;
    try { chars = JSON.stringify(W.apiMessages()).length; } catch (e) { return 0; }
    const cal = load("cal", null);                                                  // characters per token, measured on this chat
    return Math.round(chars / (cal && cal.ratio > 1 && cal.ratio < 8 ? cal.ratio : 3.2));
  }
  function draw() {
    const code = inCode();
    const budget = code ? W.StrataCode.budget?.() : null;
    if (budget) {
      used = budget.input;
      const fraction = Math.min(1, (budget.input + budget.reply_reserve) / budget.window);
      el.hidden = false;
      el.removeAttribute("role");
      el.tabIndex = 0;
      el.setAttribute("aria-controls", detail.id);
      el.setAttribute("aria-expanded", String(!detail.hidden));
      el.dataset.tone = budget.over_limit ? "red" : budget.input >= budget.summary_at ? "amber" : "";
      el.style.setProperty("--p", String(fraction));
      el.innerHTML = `<span class="rt-ctx__ring" aria-hidden="true"></span><span class="rt-ctx__txt">~${fmtK(budget.input)} / ${fmtK(budget.window)}</span>`;
      const title = `${budget.over_limit ? "Code request over budget" : budget.preview ? "Code request preview" : "Latest Code request"} · estimated input ${budget.input.toLocaleString()} tokens · ${budget.reply_reserve.toLocaleString()} reserved for reply · ${budget.remaining.toLocaleString()} left`;
      el.title = title;
      el.setAttribute("aria-label", title + ". Show context breakdown.");
      if (!detail.hidden) {
        const rows = [["Estimated input", budget.input], ["System and project instructions", budget.system], ["Tool definitions", budget.tools],
          ["Conversation and text files", budget.history], ["Images", budget.images], ["Reply reserve", budget.reply_reserve],
          ["Free after reserve", budget.remaining], [budget.window_reported ? "Model window" : "Assumed window", budget.window]];
        if (budget.engine_input != null) rows.push(["Engine-reported input", budget.engine_input]);
        detail.innerHTML = `<dl>${rows.map(([label, value]) => `<dt>${label}</dt><dd>${value.toLocaleString()}</dd>`).join("")}</dl>` +
          (budget.over_limit ? `<p>Estimated input exceeds the reply budget.</p>` : "");
      }
      return;
    }
    closeDetail();
    el.removeAttribute("aria-controls");
    el.removeAttribute("aria-expanded");
    el.setAttribute("role", "img");
    el.tabIndex = -1;
    if (!ctxSize) { el.hidden = true; return; }
    if (code) used = (W.StrataCode.used && W.StrataCode.used()) || 0;
    else if (!msgs().length) used = 0;
    el.hidden = false;
    const p = Math.min(1, used / limit()), pct = Math.round(p * 100);
    el.dataset.tone = p >= RED ? "red" : p >= AMBER ? "amber" : "";
    el.style.setProperty("--p", String(p));
    el.innerHTML = `<span class="rt-ctx__ring" aria-hidden="true"></span><span class="rt-ctx__txt">${summarising ? "Summarising…" : `${fmtK(used)} / ${fmtK(limit())}`}</span>`;
    const sum = code ? null : summaryFor();
    const t = code ? `This Code session uses about ${used.toLocaleString()} tokens (${pct}% of ${fmtK(limit())}). At ${fmtK(limit())} Code mode summarises the earlier part and goes on; the model's window is ${fmtK(ctxSize)}, but Qwen is reliable up to 256K.` : `This chat uses about ${used.toLocaleString()} tokens of context (${pct}% of ${fmtK(limit())}).` +
      (sum ? " The older part is summarised for Qwen; you still see all of it." : ` At ${fmtK(limit())} the older part is summarised so the chat stays in the range where Qwen is reliable (the window is ${fmtK(ctxSize)}).`);
    el.title = t; el.setAttribute("aria-label", t);
  }
  function measure() { used = sizeNow(); draw(); }
  async function calibrate(after) {                                                  // after a reply here: the engine's own count of the prompt it just read
    try {
      const s = await (await fetch("slots", {cache: "no-store"})).json();
      const slot = Array.isArray(s) ? s[0] : null;
      if (slot && slot.n_ctx) ctxSize = slot.n_ctx;
      const all = msgs(), last = all[all.length - 1];
      if (after && slot && slot.n_prompt_tokens > 200 && last && last.role === "assistant") {
        const sent = JSON.stringify(W.apiMessages()).length;
        const tokens = slot.n_prompt_tokens + Math.round(((last.text || "").length) / 3.5);
        store("cal", {ratio: sent / tokens});
      }
    } catch (e) { /* the server is restarting */ }
    measure();
    if (!inCode() && ctxSize && used >= limit() && !summarising && !isBusy()) summarise();
  }

  // ------------------------------------------------------------------ the line where the summary begins
  function marks() {
    document.querySelectorAll(".rt-ctx-mark").forEach((x) => x.remove());
    const sum = summaryFor(); if (!sum) return;
    const m = document.querySelector(`#chat > .st-msg[data-i="${sum.at}"]`); if (!m) return;
    const d = document.createElement("div"); d.className = "rt-ctx-mark"; d.setAttribute("role", "note");
    d.textContent = "Above this line, Qwen works from a summary to save space. Everything is still here for you.";
    m.before(d);
  }

  // ------------------------------------------------------------------ when to look
  function place() {
    const save = document.getElementById("export-btn");                               // next to the save button, in the box
    if (save && save.nextElementSibling !== el) save.after(el);
    if (el.isConnected && el.nextElementSibling !== detail) el.after(detail);
  }
  let was = false, lastChat = "", lastLen = -1, lastMode = "";
  setInterval(() => {
    place();
    const b = isBusy(), c = chatKey(), n = msgs().length;
    if (was && !b) setTimeout(() => calibrate(true), 400);                                       // a reply just ended
    else if (c !== lastChat || n !== lastLen || (W.StrataCode && W.StrataCode.mode && W.StrataCode.mode()) !== lastMode) { measure(); marks(); }
    lastMode = W.StrataCode && W.StrataCode.mode && W.StrataCode.mode();
    if (lastMode === "code") draw();                                               // the Code session's size moves as it works
    was = b; lastChat = c; lastLen = n;
  }, 1500);
  const chat = document.getElementById("chat");
  if (chat) new MutationObserver(() => { if (!document.querySelector(".rt-ctx-mark") && summaryFor()) marks(); }).observe(chat, {childList: true});
  calibrate();
  W.AlterContext = {measure, summarise, trimOld, summaryFor, get used() { return used; }, get size() { return ctxSize; }};
})(window);
