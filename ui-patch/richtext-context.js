// Show the working prompt estimate, model window and separate Chat summary threshold.
(function (W) {
  if (typeof apiMessages !== "function") return;
  const KEEP_TURNS = 3, STEP = 5, BIG = 40000, HEAD = 1000, TAIL = 200;          // old tool output
  const SUM_TOKENS = 256000, SUM_SHARE = 0.70, SUM_KEEP = 4;                       // summaries: at 256K (what Qwen was trained on), or 70% of a smaller window
  const AMBER = 0.80;                                                    // of that point
  const limit = () => Math.min(SUM_TOKENS, Math.round(ctxSize * SUM_SHARE));
  const KEY = "alter.ctx.";
  const chatKey = () => { try { return typeof chatId !== "undefined" && chatId ? String(chatId) : "one"; } catch (e) { return "one"; } };
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(KEY + k + "." + chatKey())) || d; } catch (e) { return d; } };
  const store = (k, v, chat = chatKey()) => { try { localStorage.setItem(KEY + k + "." + chat, JSON.stringify(v)); } catch (e) { /* storage full or blocked */ } };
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
    const key = chatKey(), at = users[users.length - SUM_KEEP], old = summaryFor();
    if (old && old.at >= at) return;
    summarising = true; draw();
    try {
      let prefix;
      try { messages = all.slice(0, at); prefix = W.apiMessages(); } finally { messages = all; }
      const r = await fetch("v1/chat/completions", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
        messages: [...prefix, {role: "user", content: "Write a summary of the conversation above so that it can replace it from now on. Keep: what I asked for and decided, every fact, number, name, " +
          "file path, link and result that a later answer may need, what was done and what is still open. Leave out greetings and tool output that is no longer needed. " +
          "Plain notes under short headings, at most 1500 words. Write only the summary."}],
        stream: false, max_tokens: 4000, reasoning_effort: "low", temperature: 0.2})});
      const d = await r.json();
      const text = d && d.choices && d.choices[0] && d.choices[0].message && (d.choices[0].message.content || "").trim();
      if (!r.ok || !text) throw new Error((d && d.error && (d.error.message || d.error)) || `HTTP ${r.status}`);
      store("sum", {text, time: all[at].time, head: (all[at].text || "").slice(0, 80), made: Date.now()}, key);
      if (typeof toast === "function") toast("ok", "Chat summarised", "The older part of this chat is summarised for Qwen; you still see all of it.");
    } catch (e) {
      if (typeof toast === "function") toast("warn", "Could not summarise this chat", String(e.message || e).slice(0, 200));
    } finally { summarising = false; marks(); measure(); }
  }

  // ------------------------------------------------------------------ the meter
  const input = document.getElementById("input");
  const el = document.createElement("button");
  el.type = "button"; el.className = "rt-ctx"; el.hidden = true;
  el.innerHTML = '<span class="rt-ctx__ring" aria-hidden="true"></span><span>Context</span><span class="rt-ctx__txt"></span>';
  const value = el.querySelector(".rt-ctx__txt");
  const detail = document.createElement("section");
  detail.className = "rt-ctx__detail"; detail.id = "alter-context-breakdown"; detail.hidden = true;
  detail.setAttribute("aria-label", "Context breakdown");
  detail.tabIndex = 0;
  el.setAttribute("aria-controls", detail.id);
  const inCode = () => W.StrataCode?.mode() === "code";
  const fmtK = (n) => n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M" : n >= 1000 ? Math.round(n / 1000) + "K" : String(n);
  let used = 0;
  function closeDetail() { detail.hidden = true; el.setAttribute("aria-expanded", "false"); }
  closeDetail();
  el.addEventListener("click", () => {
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
  let chatBudget = {input: 0, system: 0, history: 0, tools: 0, images: 0, summary: 0};
  const tokens = (n) => Math.round(n / 3.2);
  function promptBudget() {
    const sum = summaryFor();
    const out = {system: 0, history: 0, tools: 0, images: 0, summary: 0};
    for (const m of W.apiMessages()) {
      const body = Array.isArray(m.content) ? m.content : [{type: "text", text: m.content}];
      const text = body.reduce((n, part) => n + (typeof part?.text === "string" ? part.text.length : 0), 0);
      out.images += body.filter((p) => p?.type === "image_url" || p?.type === "image").length;
      out[m.role === "system" ? "system" : m.role === "tool" ? "tools" : "history"] += tokens(text) + 4;
      if (m.tool_calls) out.tools += tokens(JSON.stringify(m.tool_calls).length);
    }
    out.summary = Math.min(out.system, tokens(sum?.text.length || 0));
    out.system -= out.summary;
    out.input = out.system + out.history + out.tools + out.summary;
    return out;
  }
  let panelContent = "";
  function showSections(sections, notes) {
    if (detail.hidden) return;
    const html = '<h2>Context breakdown</h2>' + sections.map(([heading, rows]) =>
      `<div class="rt-ctx__section"><h3>${heading}</h3><dl>${rows.map(([label, n]) =>
        `<dt>${label}</dt><dd>${typeof n === "number" ? n.toLocaleString() : n}</dd>`).join("")}</dl></div>`
    ).join("") + notes.map((note) => `<p>${note}</p>`).join("");
    if (html !== panelContent) {
      detail.innerHTML = html;
      panelContent = html;
    }
  }
  function paint(inputTokens, windowSize, tone, state = "") {
    el.hidden = false;
    el.dataset.tone = tone;
    el.style.setProperty("--p", String(windowSize ? Math.min(1, inputTokens / windowSize) : 0));
    value.textContent = state || `~${fmtK(inputTokens)}${windowSize ? " / " + fmtK(windowSize) : " tokens"}`;
    el.setAttribute("aria-label", `Context breakdown, estimated input ${inputTokens.toLocaleString()} tokens` +
      (windowSize ? ` of ${windowSize.toLocaleString()}` : ", model window unavailable") + (state ? `, ${state}` : ""));
  }
  function draw() {
    const code = inCode();
    const budget = code ? W.StrataCode.budget?.() : null;
    const draft = tokens(input?.value.trim().length || 0);
    if (budget) {
      used = budget.input;
      const total = used + draft, remaining = Math.max(0, budget.remaining - draft);
      const over = budget.over_limit || total + budget.reply_reserve > budget.window;
      paint(total, budget.window, over ? "red" : total >= budget.summary_at ? "amber" : "");
      const summary = typeof budget.summary === "number" ? budget.summary : null;
      const source = budget.preview ? "Prepared session estimate" : "Latest request estimate";
      const inputRows = draft ? [["Estimated input with draft", total], [source, used], ["Draft text", draft]]
        : [[source, used]];
      if (budget.engine_input != null) inputRows.push(["Engine-reported input for latest call", budget.engine_input]);
      const notes = over ? ["Estimated input exceeds the space available after the reply reserve."] : [];
      showSections([
        ["Working input", inputRows],
        ["Model budget", [[budget.window_reported ? "Model window" : "Assumed model window", budget.window],
          ["Reserved for the reply", budget.reply_reserve], ["Available after reserve", remaining]]],
        ["History and other input", [[summary ? "Conversation and text files, excluding summary" : "Conversation and text files",
          budget.history - (summary || 0)], ["Summary of older turns", summary ?? "Unavailable"],
          ["System and project instructions", budget.system], ["Tool definitions", budget.tools], ["Images (estimated tokens)", budget.images]]]
      ], notes);
      return;
    }
    used = code ? W.StrataCode.used?.() || 0 : chatBudget.input;
    const total = used + draft;
    const fraction = ctxSize ? total / ctxSize : 0;
    paint(total, ctxSize, fraction >= 1 ? "red" : fraction >= AMBER || (!code && ctxSize && total >= limit()) ? "amber" : "",
      !code && summarising ? "Summarising…" : "");

    const inputRows = [[draft ? "Estimated input with draft" : "Estimated input", total]];
    if (draft) inputRows.push(["Draft text", draft]);
    const windowRows = [["Model window", ctxSize || "Unavailable"]];
    const sections = [["Working input", inputRows], ["Model budget", windowRows]];
    const notes = [];
    if (code) {
      notes.push("This session has no prepared Code breakdown yet.");
    } else {
      if (ctxSize) windowRows.push(["Summarise older history at", limit()]);
      const history = [["Active conversation and text", chatBudget.history],
        ["Summary of older messages", chatBudget.summary], ["System instructions", chatBudget.system],
        ["Tool calls and results", chatBudget.tools]];
      if (chatBudget.images) {
        history.push(["Image attachments", chatBudget.images]);
        notes.push("Image tokens are outside this text estimate.");
      }
      sections.push(["History and other input", history]);
      if (chatBudget.summary) notes.push("You can still read the full history. The model receives a summary of the older part.");
    }
    showSections(sections, notes);
  }
  function measure() {
    if (!inCode()) {
      try { chatBudget = promptBudget(); } catch (e) { return; }
    }
    draw();
  }
  async function refreshWindow() {
    let size = 0;
    try {
      const response = await fetch(W.StrataHostBase + "/replies/context", {cache: "no-store"});
      if (response.ok) size = Number((await response.json()).window) || 0;
    } catch (e) { /* native Strata still exposes its model window through slots */ }
    if (!size) {
      try {
        const slots = await (await fetch("slots", {cache: "no-store"})).json();
        size = Number(Array.isArray(slots) ? slots[0]?.n_ctx : 0) || 0;
      } catch (e) { /* backend is not available */ }
    }
    ctxSize = size;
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
  const composer = document.getElementById("composer");
  const slot = composer?.querySelector(".rt-composer__context");
  if (slot) slot.append(el);
  else document.getElementById("send-btn")?.before(el);
  composer?.append(detail);
  input?.addEventListener("input", draw);
  W.addEventListener("strata:mode", () => { closeDetail(); measure(); });

  let was = false, lastChat = "", lastLen = -1, lastMode = "";
  setInterval(() => {
    const b = isBusy(), c = chatKey(), n = msgs().length, mode = inCode() ? "code" : "chat";
    if (was && !b) setTimeout(refreshWindow, 400);                                       // a reply just ended
    else if (c !== lastChat || n !== lastLen || mode !== lastMode) {
      if (c !== lastChat || mode !== lastMode) closeDetail();
      measure();
      marks();
    }
    lastMode = mode;
    if (lastMode === "code") draw();                                               // the Code session's size moves as it works
    was = b; lastChat = c; lastLen = n;
  }, 1500);
  const chat = document.getElementById("chat");
  if (chat) new MutationObserver(() => { if (!document.querySelector(".rt-ctx-mark") && summaryFor()) marks(); }).observe(chat, {childList: true});
  refreshWindow();
  setInterval(() => { if (!isBusy() && !document.hidden) refreshWindow(); }, 15000);
  W.AlterContext = {measure, summarise, trimOld, summaryFor, get used() { return used; }, get size() { return ctxSize; }};
})(window);
