// richtext-live.js - the page side of the local formatting add-on (<Alter>\ui-patch). Loaded after app.js and richtext.js.
//  1. a short system note telling the model what this page can draw (Chat settings has no switch for it: store key
//     strata.richtext.formatHint = false turns it off)
//  2. smooth streaming: an answer's parts that did not change since the last frame are kept, not rebuilt
//  3. code: colours (highlight.js), line numbers, a wrap switch, long blocks folded
//  4. ```mermaid blocks drawn as diagrams (Mermaid, strict mode, shown as an <img>, so a diagram cannot run anything)
//  5. extras: copy a reply as rich text (tables and equations paste into Word), footnote jumps, a contents list
// Libraries are local files served by Strata itself (web/rt-hljs.min.js, web/rt-mermaid.min.js), loaded only when needed.
"use strict";
(function (W) {
  const opt = (k, d) => (typeof store !== "undefined" ? store.get("richtext." + k, d) : d);
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const loaded = new Map();
  function loadScript(url) {
    if (!loaded.has(url)) loaded.set(url, new Promise((res, rej) => {
      const s = document.createElement("script"); s.src = url; s.onload = res;
      s.onerror = () => { loaded.delete(url); s.remove(); rej(new Error("could not load " + url)); };
      document.head.append(s);
    }));
    return loaded.get(url);
  }
  const isDark = () => document.documentElement.dataset.theme === "dark";

  // ------------------------------------------------------------------ 1. the system note
  const DATE_NOTE = " Today is {today}. In web searches about the present (who holds a post now, the latest version, news, prices), write this year or no year at all, never an earlier one.";
  const today = () => new Date().toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long", year: "numeric"});
  const STYLE_NOTE = " How to write the reply: lead with the answer or the result, then what supports it. Structure earns its place: prose for a short or conversational " +
    "answer, and lists, a table or headings only when the content is multifaceted enough that they help the person scan it; bold is for labels and key values, never for emphasis. " +
    "While you work with tools, write at most one short sentence between tool calls, or nothing; do not announce each step or repeat what a tool printed. " +
    "Use headings only in a reply longer than about 300 words. Use stats and chart blocks when numbers are the point of the question, not by habit. " +
    "Do not end by restating the reply." +
    " Code blocks are only for code, commands and file contents; a set of things with a short description each (services and ports, files and what they do, options) " +
    "goes in a table, never in a code block. In a list, each item starts with a short bold label, then one or two sentences; more detail goes in sub-points under it. " +
    "Use `inline code` only for file names, commands, settings and values the reader would type or search for; ordinary words and numbers stay plain text." +
    " A long reply (an explanation, a guide, research) must be easy to follow: open with \"**In short:**\" and 3 to 5 plain sentences that give the whole answer; " +
    "then sections in a learning order, each opening with one sentence on what it gives; one idea per paragraph, at most 4 sentences; list points of at most 2 sentences. " +
    "Explain every technical term in plain words the first time it appears. Keep reference details (paper numbers, authors, versions, licences, star counts, " +
    "exact benchmark scores) out of the running text if they would interrupt the explanation. Use math notation only when the reader asked for it. " +
    "End with \"**Next steps:**\" and 2 or 3 concrete steps.";
  const SHAPE_NOTE = " An answer shaped the way this page likes it looks like this:\n\n" +
    "The build passed: 14 of 14 tests, 0.8 s.\n\n" +
    "| Check | Result |\n|---|---|\n| unit tests | **14 passed** |\n| runtime | 0.8 s |\n\n" +
    "One thing to watch: the timeout is still 10 s.\n\n" +
    "Short answers like that need no headings; a longer one may use ## and ###, a table for comparisons and a list only for truly discrete items.";
  const TURN_NOTE = "Respond to the latest user message. Use earlier turns to resolve references and build on previous work. " +
    "Only revisit an earlier request when the latest message asks for that. ";
  const NOTE = "Formatting: this chat shows GitHub Markdown. Use short paragraphs, headings only for long replies, tables for comparisons, " +
    "fenced code blocks with a language name, LaTeX math with $...$ inline and $$ on separate lines around standalone calculations, " +
    "```mermaid blocks for flowcharts, sequence diagrams and other diagrams, callouts such as > [!NOTE], > [!TIP] or > [!WARNING], " +
    "task lists with - [ ], and footnotes [^1]. Do not write HTML tags. " +
    "When citing a web page you consulted, put [Source: Page title](<exact URL>) near the claim it supports. Copy the URL from the source. " +
    "For charts write a ```chart block of JSON: {\"type\": \"line|area|bar|hbar|pie|donut|scatter|candlestick\", \"title\": \"...\", " +
    "\"x\": [labels], \"series\": [{\"name\": \"...\", \"data\": [numbers]}], \"unit\": \"$\" or \"%\"}; for candlestick each data item is " +
    "[open, high, low, close], add \"volume\": [numbers] and \"ma\": [20, 50] for moving averages. Only plot real numbers you have. " +
    "For key figures such as a stock quote write a ```stats block: [{\"label\": \"Price\", \"value\": \"$182.40\", \"change\": \"+1.2%\"}]. " +
    "Write gains and losses with a sign (+2.1%, -0.8%) so they show green and red.";
  const MOCKUP_GUIDE = {
    "design": "For this mockup, choose a clear primary action, a consistent type and spacing scale, and a restrained palette. Use an existing design brief or supplied reference when present. Design the main flow and its relevant empty, selected, or error state. Use semantic controls, visible focus, responsive CSS, and wrap long text. Keep the preview self-contained with inline styles and scripts.",
    "picker": "Project picker reference: use a compact dialog header, a Recent projects list with strong names and secondary paths, then a Browse folders section with breadcrumbs, search, and a folder list. Put Clone from GitHub in its own quieter section. Use two columns where space permits and stack them on phones. Separate the body from a footer containing the selected path and the primary Open project action. Keep long paths readable without forcing horizontal scroll.",
    "review": "When first calling show_page with this mockup, set review to true. If a button performs the main interaction from the initial screen, supply review_action with its exact accessible name as button and the new visible result as expected_text. Read the returned desktop and phone checks. Fix any actionable issues in one replacement using the same title and review true. If browser review is unavailable, say so briefly and leave the preview available.",
    "design_mode": "Call design_guide first with the kind that fits, and follow it. Then call show_page with the whole page. Alter opens it at computer and phone size, looks at it and answers with a design review: fix its points with show_page, the same title and edits, until it passes or says it was the last review. If a button performs the main interaction from the initial screen, supply review_action with its exact accessible name as button and the new visible result as expected_text."
  };
  const DESIGN_NOTE = "\n\n[Note from the chat app, not written by the user: design mode is on. If this message asks for something to look at, such as a website, app screen, dashboard, mockup or a designed document, " +
    "do this; otherwise ignore this note. ";
  function addMockupGuide(out) {
    const index = out.findLastIndex((message) => message.role === "user");
    if (index < 0) return;
    const user = out[index];
    const text = typeof user.content === "string" ? user.content :
      Array.isArray(user.content) ? user.content.filter((part) => part.type === "text").map((part) => part.text).join("\n") : "";
    const wantsMockup = /\b(?:mock[ -]?ups?|wireframes?|prototypes?)\b/i.test(text) &&
      /\b(?:create|build|design|make|show|draft|generate|revise|update|change|preview|improve|redesign)\b/i.test(text);
    const page = /\b(?:web ?sites?|web ?pages?|landing pages?|home ?pages?|app (?:screens?|ui|design)|(?:mobile|phone|web) app (?:ui|design|screens?)|dashboards?|user interface|ui design|brochures?|flyers?|posters?)\b/i.test(text) &&
      /\b(?:design|redesign|mock)/i.test(text);
    const guided = hasTool("design_guide"), mode = guided && W.AlterDesignMode === true;
    if (!wantsMockup && !mode && !(guided && page)) return;
    if (guided) {
      const known = /\b(?:project|folder) picker\b|\bchoose a project\b/i.test(text) ? MOCKUP_GUIDE.picker + " " : "";
      const add = wantsMockup || page ? "\n\n[Alter mockup guidance] " + known + MOCKUP_GUIDE.design_mode : DESIGN_NOTE + MOCKUP_GUIDE.design_mode + "]";
      out[index] = {...user, content: typeof user.content === "string" ? user.content + add : [...user.content, {type: "text", text: add}]};
      return;
    }
    const picker = /\b(?:project|folder) picker\b|\bchoose a project\b/i.test(text);
    const guide = "\n\n[Alter mockup guidance] " + MOCKUP_GUIDE.design + (picker ? " " + MOCKUP_GUIDE.picker : "") + " " + MOCKUP_GUIDE.review;
    out[index] = {...user, content: typeof user.content === "string" ? user.content + guide :
      [...user.content, {type: "text", text: guide}]};
  }

  if (typeof apiMessages === "function") {
    const orig = apiMessages;
    W.apiMessages = function () {
      const out = orig.apply(this, arguments);
      if (opt("formatHint", true) && !(out[0] && out[0].role === "system")) out.unshift({role: "system", content: TURN_NOTE + NOTE + (W.AlterStyleNote === false ? "" : STYLE_NOTE + SHAPE_NOTE) + DATE_NOTE.replace("{today}", today()) + (hasShell() ? SHELL_NOTE + (window.AlterFolderNote ? window.AlterFolderNote() : "") : "") + (hasTool("show_page") ? PAGE_NOTE : "") + (hasTool("use_browser") ? COMPUTER_NOTE : "")});
      if (hasTool("use_browser")) {                             // the person's own words: an account they did not speak of needs a click first
        const text = (c) => typeof c === "string" ? c : Array.isArray(c) ? c.map((p) => p.text || "").join("\n") : "";
        fetch(W.StrataHostBase + "/computer/said", {method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({private: holdsPrivate(), text: out.filter((m) => m.role === "user").slice(-3).map((m) => text(m.content)).join("\n")})}).catch(() => {});
      }
      // In a long chat the note at the top is far away, and a model sticks to what it said earlier ("I have no terminal",
      // written before the terminal was added). Say what is available now next to the latest question. Only the request
      // carries it; the chat on screen and the saved chat keep the person's own words.
      if (hasShell()) {
        // on every eighth message of the user, always the same ones: nothing that was sent before changes, so the model need not read it again
        const marked = out.map((m, i) => m.role === "user" ? i : -1).filter((i) => i >= 0).filter((_, n) => n % 8 === 0);
        for (const i of marked) {
          const note = "\n\n[Note from the chat app, not written by the user: right now you have a persistent PowerShell terminal on " +
            "this Windows PC through the run_command tool (the user approves each command), plus read_output and stop_job for " +
            "background jobs" + (webTools() ? ", and web search and page reading" : "") + (hasTool("show_page") ? ", show_page (shows a page you write live next to the chat)" : "") + (hasTool("use_browser") ? ", and use_browser (websites and the user's signed-in accounts) and use_apps (Windows apps)" : "") + ". If earlier replies in this chat said you " +
            "had no terminal or only web tools, that was before the terminal was added; it is available now, so use it when it helps.]";
          const u = out[i];
          if (typeof u.content === "string") out[i] = {...u, content: u.content + note};
          else if (Array.isArray(u.content)) out[i] = {...u, content: [...u.content, {type: "text", text: note}]};
        }
      }
      if (hasTool("show_page")) addMockupGuide(out);
      return out;
    };
  }
  // the shell tool (<Alter>\shell-tool): say so, or the model tends to claim it has no terminal
  const SHELL_NOTE = " You have a persistent PowerShell terminal on the user's Windows PC (run_command; the folder, variables and settings " +
    "carry over between commands; long tasks can run with background: true and be checked with read_output). The user sees each command " +
    "and approves or denies it before it runs, so use it when a command answers the question better than guessing, explain why in " +
    "its description, prefer read-only commands, and never claim you have no terminal access. If a command creates a deliverable, " +
    "print one output line per file as ALTER_ARTIFACT: followed by its path, so Alter can link it.";
  // Does this chat hold something from the person's accounts or apps? Their tools say so in their first words; anything else they say counts as yes.
  function holdsPrivate() {
    if (typeof messages === "undefined") return true;
    return messages.some((m) => (m.tools || []).some((t) => /(^|__)(use_browser|use_apps|computer_result|find_files|change_files|morning_brief|read_long)$/.test(t.tool || t.name || "") && t.result && !/^(PUBLIC PAGES ONLY|STARTED task|error:)/.test(String(t.result))));
  }
  const PAGE_NOTE = " When the user wants to see something - a mockup, a design, a prototype, a landing page, a report - make it with show_page: it appears live in the panel next to the chat. " +
    "Do not write the page with a command, open a browser, or paste the code into the chat.";
  const CHAT_NOTE = " To read a WhatsApp chat or group (a summary, who said what, what each member is like): use use_browser on WhatsApp Web, open the chat and " +
    "let it collect the conversation, which keeps every message with its sender. Do not read that off WhatsApp Desktop with use_apps: it shows a sender's name only on " +
    "the first message of a run, so the rest would be guessed. When you describe a person, use only messages that carry their name.";
  const COMPUTER_NOTE = CHAT_NOTE + " A request that needs several kinds of work (websites, apps, commands, files), or that ends in an order, a filled-in form or a message: call job_plan first, with every website, window and folder it needs, so the user approves the routine part once; record the facts a final step uses before you do that step. Not for a single question or one simple step. You can also use websites and Windows apps for the user. Choose the simplest way that fits: looking for files: find_files. Sorting, moving, renaming or deleting files: change_files. Volume, dark mode and other Windows settings: pc_settings. The user's morning brief: morning_brief. Months of a chat such as a WhatsApp group: use_browser on WhatsApp Web, whose helper collects all of it in one step (never use_apps, and never scroll by hand); or read_long when the user has exported the chat to a file, which is the most complete. Anything else on the PC that a " +
    "command can do: run_command. A new Excel or Word file, such as a report or a table to keep: make_report, with formulas for everything that is worked out. Choosing or ranking among three or more options by numbers, such as price, time or size: compare_options with every option and every condition, before you recommend, order or fill in anything; never decide it in your head. General facts and news: web search (Exa first for all online research, documentation lookups, facts, and reading a page); use use_browser only when Exa fails to return content (blocked, blank, heavy-JavaScript pages), when you must interact with a page (click, fill a form, log in), or when asked to visually inspect or screenshot a UI. When falling back to the browser, say in one short line why Exa was not enough, stop as soon as you have the data, and do not dump full raw page DOMs into context. Share prices, trends and comparisons of shares or indices: price_data, and take its figures and trend as they are; it also gives the closes for a chart, so never fetch prices with a command or a search as well. The user's own accounts (mail, portfolio, GitHub and so on), something on one particular website, or trying out an app on localhost: " +
    "use_browser. A Windows app that is open or has to be operated: use_apps, which finds the window by itself, so run no command first. The same question to several websites is one use_browser task with all the addresses. For different accounts or jobs at once, start each with wait: false and then get the results with computer_result. Both hand the whole task to a helper that sees nothing of this chat, so pass on everything the user said that matters, and add nothing they did not ask for. The user signs in to " +
    "accounts under Computer > Accounts; never ask for a password or a code. Money accounts are read only. The result may be unconfirmed: say so. When the user asks again to open, read or check an account, a site or an app, call the tool again, even if an earlier result is in this chat, because it may have changed.";
  function webTools() {
    return typeof mcpInfo !== "undefined" && (mcpInfo.servers || []).some((s) => s.status === "ready" && (s.tools || []).some((t) => /search|fetch/.test(t.tool)));
  }
  function hasShell() { return hasTool("run_command"); }
  function hasTool(name) {
    return typeof mcpInfo !== "undefined" && typeof settings !== "undefined" && settings.mcp !== false &&
      (mcpInfo.servers || []).some((s) => s.status === "ready" && (s.tools || []).some((t) => t.tool === name));
  }
  // The page reads the tool list once when it opens; a tab opened before a tool was added never offered it. Look again
  // every 15 s and when the tab comes back to the front (not while a reply is being written).
  if (typeof loadMcp === "function") {
    const again = () => { if (!(typeof busy !== "undefined" && busy)) loadMcp(); };
    setInterval(again, 15000);
    W.addEventListener("focus", again);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) again(); });
  }

  // ------------------------------------------------------------------ 2. smooth streaming
  const HTML = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
  const keyOf = new WeakMap();
  function morph(box, html) {
    const t = document.createElement("template");
    HTML.set.call(t, html);
    const fresh = [...t.content.childNodes];
    const old = [...box.childNodes].filter((n) => !n.classList?.contains("rt-steps"));
    let i = 0;
    for (; i < fresh.length; i++) {
      const n = fresh[i], k = n.nodeType === 1 ? n.outerHTML : n.textContent, o = old[i];
      if (o && keyOf.get(o) === k) continue;                    // unchanged: keep the node (selection, drawn math, previews stay)
      keyOf.set(n, k);
      if (o) box.replaceChild(n, o); else box.appendChild(n);
    }
    for (; i < old.length; i++) old[i].remove();
  }
  function requestError(m) {
    return m?.role === "assistant" && !!m.error && !m.rtLetGo &&
      !/^(?:AbortError|(?:stopped|cancelled|canceled) by (?:you|the user))\b/i.test(String(m.error));
  }
  function chatRequestFailed() {
    return typeof messages !== "undefined" && (typeof busy === "undefined" || !busy) && requestError(messages.at(-1));
  }
  function restoreDraft(text) {
    const input = document.querySelector("#composer textarea");
    if (!input || typeof text !== "string" || !text.trim()) return;
    const draft = input.value;
    if (draft !== text && !draft.endsWith("\n\n" + text)) {
      input.setRangeText((draft ? "\n\n" : "") + text, draft.length, draft.length, "end");
      input.dispatchEvent(new Event("input", {bubbles: true}));
    }
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  }
  function restoreChatButton(bubble, message, streaming) {
    bubble.querySelector("[data-rt-restore-chat]")?.remove();
    if (streaming || !requestError(message) || message.text || message.reasoning || message.tools?.length ||
        message.tool_calls?.length || typeof messages === "undefined") return;
    const index = messages.indexOf(message), user = messages[index - 1];
    if (user?.role !== "user" || typeof user.text !== "string" || !user.text.trim() || user.images?.length || user.files?.length || user.attachments?.length) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "rt-f__btn rt-restore-prompt";
    button.dataset.rtRestoreChat = "";
    button.textContent = "Restore prompt";
    button.addEventListener("click", () => {
      if (W.StrataCode?.mode() !== "code" && messages.indexOf(message) >= 0) restoreDraft(user.text);
    });
    bubble.append(button);
  }
  const morphChatAnswers = new WeakSet();
  const nativePaintAnswer = typeof paintAnswer === "function" ? paintAnswer : null;
  if (nativePaintAnswer) {
    W.paintAnswer = function (bubble, html) {
      // Modern Strata patches child nodes directly. Use the same block keys as Code so a
      // closing fence counts as a change even when the text inside the block is identical.
      if (morphChatAnswers.has(bubble)) return morph(bubble, html);
      return nativePaintAnswer.apply(this, arguments);
    };
  }
  if (typeof updateAssistant === "function") {
    const orig = updateAssistant;
    W.updateAssistant = function (el, m, streaming) {
      const bubble = el && el.querySelector(".st-bubble");
      const plain = !bubble || m.error || (!m.text && streaming && !(m.tools && m.tools.length));
      if (!plain) {
        if (nativePaintAnswer) morphChatAnswers.add(bubble);
        else Object.defineProperty(bubble, "innerHTML", {configurable: true, get() { return HTML.get.call(this); }, set(h) { morph(this, h); }});
      }
      try { return orig.apply(this, arguments); }
      finally {
        if (!plain) {
          if (nativePaintAnswer) morphChatAnswers.delete(bubble);
          else delete bubble.innerHTML;
        }
        if (bubble) {
          try {
            chatActivity(bubble, m, streaming);
            const reply = {text: m.text, streaming};
            enhance(el, bubble, reply);
            if (streaming || m.error || m.stopped) clearSources(el);
            else renderSources(el, bubble, citedWebUrls((m.tools || []).filter((tool) => tool.ok)));
            attachChatMarkdown(el, !streaming && !m.error && !m.stopped ? m.text : "");
            deliverablesAtEnd(el, {
              files: streaming ? [] : m.rtFiles,
              chapter: !streaming && !m.error && !m.stopped ? {bubble, text: m.text} : null,
              checkMarkdown: !streaming && !m.error && !m.stopped
            });
          } catch (e) { console.warn("richtext:", e); }
        }
        if (bubble) restoreChatButton(bubble, m, streaming);
      }
    };
  }

  // ------------------------------------------------------------------ 3. code
  const FOLD_LINES = 40;
  const ALIAS = {py: "python", js: "javascript", ts: "typescript", sh: "bash", zsh: "bash", ps1: "powershell", ps: "powershell",
                 pwsh: "powershell", cmd: "dos", bat: "dos", yml: "yaml", md: "markdown", html: "xml", svg: "xml", rs: "rust",
                 "c++": "cpp", cs: "csharp", kt: "kotlin", tex: "latex", patch: "diff", docker: "dockerfile", console: "bash", text: "plaintext", txt: "plaintext"};
  let hljsWanted = false;
  function colour(box, done) {
    const code = box.querySelector("pre > code");
    if (!code || code.dataset.rtHl) return;
    if (!W.hljs) {
      if (!hljsWanted) { hljsWanted = true; loadScript("web/rt-hljs.min.js").then(() => recolourAll()).catch((e) => console.warn("richtext:", e)); }
      return;
    }
    let lang = (box.dataset.rtLang || "").trim();
    lang = ALIAS[lang] || lang;
    const text = code.textContent;
    if (text.length > 200000) return;
    let r = null;
    try {
      if (lang && W.hljs.getLanguage(lang)) r = W.hljs.highlight(text, {language: lang, ignoreIllegals: true});
      else if (!lang) { box.dataset.rtPlain = "1"; const h = box.querySelector(".st-code__head > span:first-child"); if (h && h.textContent === "code") h.textContent = "text"; }
    } catch (e) { r = null; }
    if (!r) return;
    HTML.set.call(code, r.value);                              // highlight.js escapes the code itself
    code.classList.add("hljs");
    code.dataset.rtHl = "1";
  }
  function codeTools(box, done) {
    if (box.dataset.rtTools) return;
    const pre = box.querySelector(":scope > pre");
    if (!pre) return;
    const lines = pre.textContent.replace(/\n$/, "").split("\n").length;
    const plain = !(box.dataset.rtLang || "").trim();
    if (plain) { box.dataset.rtPlain = "1"; const h = box.querySelector(".st-code__head > span:first-child"); if (h && h.textContent === "code") h.textContent = "text"; }
    if (lines >= 4 && !(plain && lines <= 15) && !box.querySelector(":scope > .rt-ln")) {
      const ln = document.createElement("div");
      ln.className = "rt-ln"; ln.setAttribute("aria-hidden", "true");
      ln.textContent = Array.from({length: lines}, (_, i) => i + 1).join("\n");
      box.insertBefore(ln, pre);
      box.classList.add("rt-has-ln");
    }
    if (!done) return;                                         // buttons and folding once the block is complete
    box.dataset.rtTools = "1";
    const btns = box.querySelector(".st-code__btns");
    if (btns && lines > 1) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "st-btn st-btn--icon rt-wrapbtn"; b.dataset.rtWrap = "";
      b.setAttribute("aria-pressed", "false"); b.title = "Wrap long lines"; b.setAttribute("aria-label", "Wrap long lines");
      b.textContent = "↩";
      btns.prepend(b);
    }
    if (lines > FOLD_LINES) {
      box.classList.add("rt-folded");
      const f = document.createElement("button");
      f.type = "button"; f.className = "rt-fold"; f.dataset.rtFold = String(lines);
      f.textContent = `Show all ${lines} lines`;
      box.append(f);
    }
  }

  // ------------------------------------------------------------------ 4. mermaid
  const diagrams = new Map();          // theme + source -> Promise<{ok, src|error}>
  let mermaidSeq = 0, mermaidQueue = Promise.resolve();
  function mermaidSvg(source, print = false) {
    const theme = !print && isDark() ? "dark" : "default", key = theme + "\u0000" + source;
    if (diagrams.has(key)) return diagrams.get(key);
    if (diagrams.size > 100) diagrams.delete(diagrams.keys().next().value);
    const job = mermaidQueue.then(() => loadScript("web/rt-mermaid.min.js")).then(async () => {
      const M = W.mermaid;
      M.initialize({startOnLoad: false, securityLevel: "strict", theme, htmlLabels: false, flowchart: {htmlLabels: false},
                    fontFamily: "'Segoe UI', system-ui, sans-serif", suppressErrorRendering: true});
      const id = "rt-mermaid-" + (++mermaidSeq);
      try {
        await M.parse(source);
        const {svg} = await M.render(id, source);
        return {ok: true, src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg)};
      } catch (e) {
        return {ok: false, error: String((e && e.message) || e).split("\n")[0].slice(0, 200)};
      } finally {
        for (const x of [id, "d" + id, "i" + id]) { const n = document.getElementById(x); if (n) n.remove(); }
      }
    }).catch((e) => {
      diagrams.delete(key);
      return {ok: false, retry: true, error: "Mermaid could not load: " + e.message};
    });
    mermaidQueue = job.then(() => undefined);
    diagrams.set(key, job);
    return job;
  }
  function diagram(box) {
    if (box.dataset.rtDiagram) return;
    box.dataset.rtDiagram = "pending";
    const source = box.querySelector(":scope > pre").textContent;
    const view = document.createElement("div");
    view.className = "rt-diagram"; view.textContent = "Drawing the diagram…";
    box.querySelector(".st-code__head").after(view);
    box.dataset.rtView = "diagram";
    mermaidSvg(source).then((r) => {
      if (!box.isConnected) return;
      if (!r.ok) {
        delete box.dataset.rtView;
        view.className = "rt-diagram rt-diagram--error";
        view.textContent = r.retry ? r.error + ". Showing the diagram source. " : "Mermaid syntax error: " + r.error;
        if (r.retry) {
          const retry = document.createElement("button");
          retry.type = "button";
          retry.className = "st-btn";
          retry.textContent = "Retry diagram";
          retry.addEventListener("click", () => {
            view.remove();
            delete box.dataset.rtDiagram;
            diagram(box);
          });
          view.append(retry);
        }
        return;
      }
      box.dataset.rtDiagram = "1";
      view.textContent = "";
      const img = document.createElement("img");
      img.alt = "Diagram"; img.src = r.src; img.decoding = "async";
      view.append(img);
      const btns = box.querySelector(".st-code__btns");
      if (btns && !btns.querySelector("[data-rt-view]")) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "st-btn rt-viewbtn"; b.dataset.rtView = ""; b.textContent = "Code";
        btns.prepend(b);
      }
    });
  }

  // ------------------------------------------------------------------ 5. extras
  function contents(el, bubble, streaming) {
    const old = el.querySelector(":scope > .rt-toc");
    if (streaming) { if (old) old.remove(); return; }
    const hs = [...bubble.querySelectorAll(":scope > h2.rt-h, :scope > h3.rt-h")];
    if (hs.length < 5 || bubble.textContent.length < 6000) { if (old) old.remove(); return; }
    const d = old || document.createElement("details");
    d.className = "rt-toc";
    HTML.set.call(d, `<summary>Contents · ${hs.length} sections</summary><ol>${hs.map((h, i) =>
      `<li class="rt-toc--${h.tagName.toLowerCase()}"><button type="button" data-rt-goto="${i}">${E(h.textContent)}</button></li>`).join("")}</ol>`);
    if (!old) el.insertBefore(d, bubble);
  }
  // Match tool previews to the reason the tool was called.
  const PURPOSE = ["description", "objective", "query", "goal", "title", "why", "question", "name", "path", "folder", "url"];
  function purpose(t) {
    const a = t && t.arguments;
    if (!a || typeof a !== "object") return "";
    for (const k of PURPOSE) { const v = a[k]; if (typeof v === "string" && v.trim()) return v.trim().replace(/\s+/g, " "); }
    if (Array.isArray(a.urls) && a.urls[0]) return "Read " + a.urls[0];
    if (Array.isArray(a.symbols) && a.symbols.length) return "Prices: " + a.symbols.join(", ");
    if (typeof a.command === "string") return a.command.replace(/\s+/g, " ");
    return "";
  }
  const secs = (ms) => ms >= 60000 ? Math.floor(ms / 60000) + " min " + Math.round(ms % 60000 / 1000) + " s" : (ms / 1000).toFixed(ms < 10000 ? 1 : 0) + " s";
  const activityViews = new WeakMap();

  // A group contains observable steps. Keep its button and disclosure state as
  // tools update, while the existing tool cards still own their actions.
  function activity(container, stepFor) {
    const previous = activityViews.get(container) || new Map();
    const current = new Map();
    const groups = [];
    let group = null;
    for (const row of container.children) {
      if (row.hidden || row.classList.contains("rt-steps")) continue;
      const step = stepFor(row);
      if (!step) { group = null; continue; }
      if (!group) { group = []; groups.push(group); }
      group.push({row, ...step});
    }
    function show(view) {
      view.button.setAttribute("aria-expanded", String(view.open));
      for (const {row} of view.steps) {
        row.classList.add("rt-step");
        row.classList.toggle("rt-step--hidden", !view.open);
      }
    }
    for (const steps of groups) {
      const key = steps[0].id;
      let view = previous.get(key);
      if (!view) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "rt-steps";
        button.innerHTML = '<svg class="st-icon st-icon--sm rt-steps__chev" aria-hidden="true"><use href="web/sprite.svg#i-chevron"></use></svg>' +
          '<span class="rt-steps__what"></span><span class="rt-steps__now" hidden><span class="rt-steps__dot" aria-hidden="true"></span><span></span></span>';
        view = {button, open: false};
        button.addEventListener("click", () => { view.open = !view.open; show(view); });
      }
      view.steps = steps;
      const bits = [`Activity · ${steps.length} ${steps.length === 1 ? "step" : "steps"}`];
      const failed = steps.filter((step) => step.status === "error").length;
      const elapsed = steps.reduce((sum, step) => sum + (step.ms || 0), 0);
      const active = steps.find((step) => step.status === "running" || step.status === "writing");
      if (elapsed) bits.push(secs(elapsed));
      if (failed) bits.push(`${failed} failed`);
      const summary = view.button.querySelector(".rt-steps__what");
      const label = bits.join(" · ");
      if (summary.textContent !== label) summary.textContent = label;
      const now = view.button.querySelector(".rt-steps__now");
      now.hidden = !active;
      const title = active?.label || "";
      if (now.lastElementChild.textContent !== title) now.lastElementChild.textContent = title;
      if (view.button.nextElementSibling !== steps[0].row) container.insertBefore(view.button, steps[0].row);
      show(view);
      current.set(key, view);
    }
    for (const [key, view] of previous) if (!current.has(key)) view.button.remove();
    if (current.size) activityViews.set(container, current);
    else activityViews.delete(container);
  }

  function chatActivity(bubble, message, streaming) {
    activity(bubble, (row) => {
      if (!row.matches(".tool-call")) return null;
      const index = Number(row.dataset.tool);
      const tool = message.tools?.[index];
      const preview = row.querySelector(".tool-call__preview");
      const why = purpose(tool);
      if (preview && why && preview.textContent !== why) {
        preview.title = preview.textContent.trim().slice(0, 300);
        preview.textContent = why;
      }
      return {id: tool?.id ?? index, status: streaming ? tool?.state : (tool?.state === "error" ? "error" : "done"),
        label: why || tool?.tool || tool?.name || "Working", ms: tool?.ms};
    });
  }

  const SOURCE_LABEL = /^source:\s*/i;
  const SOURCE_HEADING = /^(?:sources?|references|citations)\s*:?$/i;
  function sourceUrl(raw) {
    if (!/^https?:\/\//i.test(raw || "")) return null;
    try {
      const url = new URL(raw);
      return url.username || url.password ? null : url;
    } catch { return null; }
  }
  function citedWebUrls(tools) {
    const urls = new Set();
    for (const tool of tools) {
      if (!/(?:^|__)web_(?:search|fetch)_exa$/.test(tool.tool || tool.name || "")) continue;
      for (const match of String(tool.result || "").matchAll(/https?:\/\/[^\s<>"'`]+/gi)) {
        const url = sourceUrl(match[0]);
        if (url) urls.add(url.href);
      }
    }
    return urls;
  }
  function clearSources(el) {
    el.querySelector(":scope > .rt-chat-sources")?.remove();
  }
  function renderSources(el, bubble, lookedUp) {
    let card = el.querySelector(":scope > .rt-chat-sources");
    const sources = new Map();
    let inSources = false;
    for (const block of bubble.children) {
      if (block.matches(".rt-steps, .tool-call, .tool-image, .st-code")) continue;
      if (block.matches("h1, h2, h3, h4, h5, h6")) {
        inSources = SOURCE_HEADING.test(block.textContent.trim());
      } else if (block.matches("p") && block.firstElementChild?.matches("strong") &&
          SOURCE_HEADING.test(block.textContent.trim())) inSources = true;
      for (const link of block.querySelectorAll("a[href]")) {
        const url = sourceUrl(link.getAttribute("href"));
        const label = link.textContent.trim();
        const citation = !!url && (inSources || SOURCE_LABEL.test(label) || lookedUp.has(url.href));
        link.classList.toggle("rt-chat-source", citation && !inSources);
        if (!citation) continue;
        const caption = label.replace(SOURCE_LABEL, "").trim();
        const title = sourceUrl(caption) ? "" : caption;
        const existing = sources.get(url.href);
        if (!existing || (!existing.title && title)) {
          sources.set(url.href, {title, address: url.href.slice(url.protocol.length + 2)});
        }
      }
    }

    if (!sources.size) { card?.remove(); return; }
    const signature = JSON.stringify([...sources]);
    if (card?.dataset.sources === signature) return;
    if (!card) {
      card = document.createElement("details");
      card.className = "rt-chat-sources";
      el.insertBefore(card, el.querySelector(":scope > .rt-created"));
    }
    card.dataset.sources = signature;
    card.innerHTML = `<summary>Sources <span>· ${sources.size}</span></summary><ul>${[...sources].map(([href, {title, address}]) =>
      `<li><a href="${E(href)}" target="_blank" rel="noopener noreferrer"><span>${E(title || address)}</span>` +
      `${title ? `<small>${E(address)}</small>` : ""}</a></li>`).join("")}</ul>`;
  }
  function richButton(el, m, streaming) {
    const meta = el.querySelector(".st-msg__meta");
    let b = meta && meta.querySelector("[data-rt-richcopy]");
    if (meta && !b) {
      b = document.createElement("button");
      b.type = "button"; b.className = "st-btn st-btn--icon rt-richbtn"; b.dataset.rtRichcopy = "";
      b.title = "Copy with formatting: tables, equations and lists paste into Word, Docs or email";
      b.setAttribute("aria-label", "Copy with formatting");
      HTML.set.call(b, '<svg class="st-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4h9a2 2 0 0 1 2 2v11M6 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2zM7 12h7M7 15.5h7M7 19h4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>');
      const plain = meta.querySelector("[data-msg-copy]");
      if (plain) plain.after(b); else meta.append(b);
    }
    if (b) b.hidden = streaming || !m.text;
  }
  function richHtml(bubble) {
    const c = bubble.cloneNode(true);
    c.querySelectorAll(".rt-steps, .st-code__btns, .rt-table__bar, .rt-ln, .rt-fold, .rt-fnback, .tool-call, .st-code__preview, .rt-diagram--error").forEach((n) => n.remove());
    c.querySelectorAll(".st-code[data-rt-view='diagram'] > pre").forEach((n) => n.remove());
    c.querySelectorAll(".katex").forEach((k) => { const mm = k.querySelector("math"); if (mm) k.replaceWith(mm); });   // Word reads MathML as equations
    c.querySelectorAll("table").forEach((t) => { t.setAttribute("border", "1"); t.style.borderCollapse = "collapse"; });
    c.querySelectorAll("th, td").forEach((x) => { x.style.padding = "4px 8px"; x.style.border = "1px solid #999"; });
    c.querySelectorAll("th").forEach((x) => { x.style.background = "#eee"; });
    c.querySelectorAll("pre").forEach((p) => { p.style.fontFamily = "Consolas, monospace"; p.style.background = "#f6f8fa"; p.style.padding = "8px"; });
    c.querySelectorAll(".st-code__head").forEach((h) => { h.style.fontSize = "smaller"; h.style.color = "#666"; });
    c.querySelectorAll(".rt-callout").forEach((x) => { x.style.borderLeft = "4px solid #888"; x.style.padding = "4px 10px"; x.style.background = "#f4f4f4"; });
    c.querySelectorAll("[data-rt-fn]").forEach((x) => x.replaceWith(document.createTextNode(x.textContent)));
    return `<div style="font-family: 'Segoe UI', Calibri, sans-serif">${HTML.get.call(c)}</div>`;
  }

  async function checkMarkdown(body) {
    const response = await fetch(W.StrataHostBase + "/chat-markdown", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "The Markdown checker is unavailable.");
    return data;
  }

  function markdownReport(check) {
    const issues = (check.issues || []).map((issue) =>
      `<details><summary>Line ${E(issue.line)} <code>${E(issue.rule)}</code> ${E(issue.message)}</summary>
        <pre><code>${E(issue.source || "")}</code></pre></details>`).join("");
    return `<div class="rt-md__status" data-state="${E(check.status)}">${E(check.detail)}</div>${issues}`;
  }

  const replyMarkdown = new WeakMap();
  function attachChatMarkdown(el, text) {
    const previous = replyMarkdown.get(el);
    if (previous?.text === text) return;
    previous?.panel.remove();
    replyMarkdown.delete(el);
    if (typeof text !== "string" || !text.trim()) return;
    const panel = document.createElement("div");
    panel.className = "rt-md rt-md--reply";
    panel.innerHTML = '<button type="button" class="rt-created__action">Check formatting</button><div aria-live="polite"></div>';
    const button = panel.querySelector("button"), output = panel.lastElementChild;
    button.addEventListener("click", async () => {
      button.disabled = true;
      output.textContent = "Checking formatting…";
      try {
        const {check} = await checkMarkdown({action: "reply", text});
        output.innerHTML = markdownReport(check);
      } catch (error) { output.textContent = error.message; }
      finally { button.disabled = false; }
    });
    const deliverables = el.querySelector(":scope > .rt-created");
    if (deliverables) deliverables.before(panel); else el.append(panel);
    replyMarkdown.set(el, {text, panel});
  }

  function bindMarkdownFile(panel) {
    const id = panel.dataset.markdownFile;
    const output = panel.querySelector("[data-md-result]");
    let proposal = "";
    let lastCheck = null;
    async function run(action) {
      if (panel.dataset.pending) return;
      fileMarkdownObserver?.unobserve(panel);
      if (action === "cancel") {
        proposal = "";
        render({check: lastCheck});
        return;
      }
      panel.dataset.pending = "1";
      output.textContent = action === "apply" ? "Applying reviewed fix…" : "Checking Markdown…";
      try {
        const data = await checkMarkdown({action, id, ...(action === "apply" ? {proposal} : {})});
        proposal = data.proposal || "";
        lastCheck = data.check;
        render(data);
      } catch (error) {
        proposal = "";
        output.innerHTML = `<div class="rt-md__status" data-state="incomplete">${E(error.message)}</div>`
          + '<button type="button" class="rt-created__action" data-md-action="check">Recheck Markdown</button>';
      } finally { delete panel.dataset.pending; }
    }
    function render(data) {
      if (proposal && data.diff) {
        const lines = data.diff.split("\n").map((line) => {
          const kind = line.startsWith("+++") || line.startsWith("---") ? "h" :
            line.startsWith("@@") ? "at" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "ctx";
          return `<span class="rt-diff--${kind}">${E(line) || " "}</span>`;
        }).join("\n");
        output.innerHTML = `<div class="rt-md__status">Review Markdown changes</div><pre class="rt-approve__diff">${lines}</pre>
          <div class="rt-md__buttons"><button type="button" class="st-btn st-btn--primary" data-md-action="apply">Apply Markdown fix</button>
          <button type="button" class="rt-created__action" data-md-action="cancel">Cancel</button></div>`;
        return;
      }
      output.innerHTML = (data.applied ? '<div class="rt-md__status">Fix applied. Rechecked below.</div>' : "") +
        markdownReport(data.check) + '<div class="rt-md__buttons">' +
        (data.check.fixable ? '<button type="button" class="rt-created__action" data-md-action="preview">Fix Markdown</button>' : "") +
        '<button type="button" class="rt-created__action" data-md-action="check">Recheck Markdown</button></div>';
    }
    panel.addEventListener("click", (event) => {
      const button = event.target.closest("[data-md-action]");
      if (button) run(button.dataset.mdAction);
    });
    if (!fileMarkdownObserver) run("check");
    else {
      panel.checkMarkdown = () => run("check");
      fileMarkdownObserver.observe(panel);
    }
  }

  const fileMarkdownObserver = typeof IntersectionObserver === "function" ? new IntersectionObserver((entries, observer) => {
    for (const {target, isIntersecting} of entries) {
      if (isIntersecting || !target.isConnected) observer.unobserve(target);
      if (isIntersecting && target.isConnected) target.checkMarkdown();
    }
  }) : null;

  function deliverablesAtEnd(el, {files, chapter, checkMarkdown: checkFiles = false}) {
    let card = el.querySelector(":scope > .rt-created");
    const seen = new Set();
    const rows = (Array.isArray(files) ? files : []).filter((file) => {
      if (!file || !/^[0-9a-f]{32}$/.test(file.id) || seen.has(file.id)) return false;
      seen.add(file.id);
      return true;
    });
    const hasChapter = !!(chapter?.text?.trim() && W.AlterChapters);
    if (!rows.length && !hasChapter) {
      for (const panel of card?.querySelectorAll("[data-markdown-file]") || []) fileMarkdownObserver?.unobserve(panel);
      card?.remove();
      return;
    }
    if (!card) {
      card = document.createElement("section");
      card.className = "rt-created";
      card.setAttribute("aria-label", "Deliverables");
      card.innerHTML = '<div class="rt-created__row" data-deliverable-chapter hidden></div><ul hidden></ul>';
      el.append(card);
      card.addEventListener("click", fileAction);
    }
    const chapterRow = card.querySelector("[data-deliverable-chapter]");
    chapterRow.hidden = !hasChapter;
    if (hasChapter) W.AlterChapters.attach(chapterRow, chapter.bubble, chapter.text);

    const list = card.querySelector("ul"), key = JSON.stringify([rows, checkFiles]);
    if (list.dataset.files !== key) {
      list.dataset.files = key;
      list.hidden = !rows.length;
      for (const panel of list.querySelectorAll("[data-markdown-file]")) fileMarkdownObserver?.unobserve(panel);
      list.innerHTML = rows.map((file) => {
        const name = E(file.name || "Created file");
        const markdown = checkFiles && /\.m(?:d|arkdown)$/i.test(file.name || "");
        return `<li class="rt-created__row"><span class="rt-created__name" title="${name}">${name}</span>
          <div class="rt-created__actions">
            ${file.preview ? `<button type="button" class="rt-created__action" data-rt-file-preview="${file.id}" aria-label="Preview ${name}">Preview</button>` : ""}
            <a class="rt-created__action" href="${E(W.StrataHostBase)}/artifacts/download?id=${file.id}" data-rt-file="${file.id}" download="${name}" aria-label="Download ${name}">Download</a>
          </div>${markdown ? `<div class="rt-md rt-md--file" data-markdown-file="${file.id}">
            <div data-md-result aria-live="polite"><button type="button" class="rt-created__action" data-md-action="check">Check Markdown</button></div>
          </div>` : ""}</li>`;
      }).join("");
      for (const panel of list.querySelectorAll("[data-markdown-file]")) bindMarkdownFile(panel);
    }
  }

  async function fileAction(event) {
    const target = event.target.closest("[data-rt-file], [data-rt-file-preview]");
    if (!target) return;
    event.preventDefault();
    try {
      if (target.dataset.rtFilePreview) {
        const r = await fetch(W.StrataHostBase + "/artifacts/preview", {method: "POST",
          headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: target.dataset.rtFilePreview})});
        const data = await r.json();
        if (!r.ok) throw new Error(data.error);
        await W.StrataPreview.openPage(data.id);
        return;
      }
      const r = await fetch(target.href, {cache: "no-store"});
      if (!r.ok) throw new Error("This file is no longer available.");
      const link = document.createElement("a"), url = URL.createObjectURL(await r.blob());
      link.href = url;
      link.download = target.download;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (error) {
      if (typeof toast === "function") toast("warn", "Could not open file", error.message);
    }
  }

  function enhance(el, bubble, reply) {
    const {streaming} = reply;
    for (const box of bubble.querySelectorAll(".st-code")) {
      const done = box.dataset.rtDone === "1";                // the closing fence has arrived
      if ((box.dataset.rtLang || "") === "mermaid") { if (done) diagram(box); continue; }
      if (W.StrataRichCharts && W.StrataRichCharts.handles(box.dataset.rtLang || "")) { if (done) W.StrataRichCharts.render(box); continue; }
      colour(box, done);
      codeTools(box, done);
    }
    contents(el, bubble, streaming);
    richButton(el, reply, streaming);
  }
  function redrawAll() { if (typeof renderChat === "function") renderChat(); }   // only at load: renderChat replaces every message
  // after highlight.js arrives: colour the blocks already on screen in place (a reply that is streaming keeps its element)
  function recolourAll() {
    for (const box of document.querySelectorAll(".st-bubble .st-code")) {
      if ((box.dataset.rtLang || "") === "mermaid") continue;
      colour(box, box.dataset.rtDone === "1");
    }
  }
  // after a theme switch: draw the diagrams again in the new colours, in place
  function rediagramAll() {
    for (const box of document.querySelectorAll(".st-code[data-rt-diagram]")) {
      box.querySelectorAll(":scope > .rt-diagram, [data-rt-view]").forEach((n) => { if (n !== box) n.remove(); });
      delete box.dataset.rtDiagram; delete box.dataset.rtView;
      diagram(box);
    }
  }

  // ------------------------------------------------------------------ clicks
  const chat = document.getElementById("chat");
  if (chat) chat.parentElement.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-rt-wrap], [data-rt-fold], [data-rt-view], [data-rt-richcopy], [data-rt-fn], [data-rt-fn-back], [data-rt-goto]");
    if (!t || t.classList.contains("st-code")) return;
    const msg = t.closest(".st-msg, .rt-c--ai");
    if (!msg) return;
    if (t.hasAttribute("data-rt-wrap")) {
      const box = t.closest(".st-code"), on = !box.classList.contains("rt-wrap");
      box.classList.toggle("rt-wrap", on); t.setAttribute("aria-pressed", String(on));
    } else if (t.hasAttribute("data-rt-fold")) {
      const box = t.closest(".st-code"), open = box.classList.toggle("rt-folded");
      t.textContent = open ? `Show all ${t.dataset.rtFold} lines` : "Show less";
      if (open) box.scrollIntoView({block: "nearest"});
    } else if (t.hasAttribute("data-rt-view")) {
      const box = t.closest(".st-code"), toCode = box.dataset.rtView === "diagram";
      if (toCode) delete box.dataset.rtView; else box.dataset.rtView = "diagram";
      t.textContent = toCode ? "Diagram" : "Code";
    } else if (t.hasAttribute("data-rt-richcopy")) {
      const bubble = msg.querySelector(".st-bubble");
      const html = richHtml(bubble), plain = bubble.innerText;
      try {
        await navigator.clipboard.write([new ClipboardItem({"text/html": new Blob([html], {type: "text/html"}), "text/plain": new Blob([plain], {type: "text/plain"})})]);
        const was = t.textContent; t.textContent = "Copied"; setTimeout(() => { t.textContent = was; }, 1200);
      } catch (err) { if (typeof toast === "function") toast("warn", "Could not copy", String(err.message || err)); }
    } else if (t.hasAttribute("data-rt-fn")) {
      const d = msg.querySelector(`[data-rt-fn-def="${t.dataset.rtFn}"]`);
      if (d) { d.scrollIntoView({block: "center", behavior: "smooth"}); flash(d); }
    } else if (t.hasAttribute("data-rt-fn-back")) {
      const r = msg.querySelector(`[data-rt-fn="${t.dataset.rtFnBack}"]`);
      if (r) { r.scrollIntoView({block: "center", behavior: "smooth"}); flash(r); }
    } else if (t.hasAttribute("data-rt-goto")) {
      const hs = msg.querySelectorAll(".st-bubble > h2.rt-h, .st-bubble > h3.rt-h");
      const h = hs[+t.dataset.rtGoto];
      if (h) { if (typeof stickToBottom !== "undefined") stickToBottom = false; h.scrollIntoView({block: "start", behavior: "smooth"}); flash(h); }
    }
  });
  function flash(n) { n.classList.remove("rt-flash"); void n.offsetWidth; n.classList.add("rt-flash"); }

  // a theme switch redraws diagrams in the new colours
  new MutationObserver(() => { if (document.querySelector(".st-code[data-rt-diagram]")) rediagramAll(); })
    .observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});

  W.StrataRichLive = {morph, activity, enhance, deliverablesAtEnd, richHtml, mermaidSvg, citedWebUrls, renderSources, clearSources, NOTE, restoreDraft, requestFailed: chatRequestFailed};
  redrawAll();
})(window);
