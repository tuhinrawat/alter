// richtext-code.js - Code mode for Strata's chat (local add-on). A Chat | Code switch in the message bar. In Code mode the
// page works on one project folder: a project bar (folder, git branch, sessions), the agent's work as it happens (its
// words, every tool it uses, the task list) and the message box sends to the local agent (<Alter>\shell-tool\agent.py)
// instead of the chat. Chat mode is untouched.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const chat = document.getElementById("chat");
  const form = document.getElementById("composer");
  const box = form && form.querySelector("textarea");
  const barRow = form && form.querySelector(".st-composer__bar");
  if (!chat || !form || !box || !barRow) return;
  const ls = {get: (k, d) => { try { const v = localStorage.getItem("strata.code." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
              set: (k, v) => { try { localStorage.setItem("strata.code." + k, JSON.stringify(v)); } catch (e) {} }};
  async function api(path, body) {
    const r = await fetch(BASE + path, body === undefined ? {cache: "no-store"} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const say = (kind, title, text) => (typeof toast === "function" ? toast(kind, title, text, 6000) : alert(title + "\n" + text));

  // ------------------------------------------------------------------ the switch
  const sw = document.createElement("div");
  sw.className = "rt-mode"; sw.setAttribute("role", "radiogroup"); sw.setAttribute("aria-label", "Mode");
  sw.innerHTML = `<button type="button" data-mode="chat" role="radio">Chat</button><button type="button" data-mode="code" role="radio">Code</button>`;
  barRow.prepend(sw);

  // ------------------------------------------------------------------ the Code view
  const view = document.createElement("section");
  view.className = "rt-code"; view.hidden = true;
  view.innerHTML = `
    <div class="rt-code__main">
    <div class="rt-code__bar">
      <button type="button" class="rt-code__proj" data-code-pick title="Choose a project folder"><span class="rt-code__projname">Choose a project</span> ▾</button>
      <span class="rt-code__meta"></span>
      <span class="rt-code__right">
        <select class="rt-code__modesel" aria-label="Ask" title="What Qwen may do without asking">
          <option value="ask">Ask</option><option value="accept">Accept edits</option><option value="plan">Plan only</option></select>
        <button type="button" class="rt-code__btn" data-code-run>Run &amp; Test</button>
        <button type="button" class="rt-code__btn rt-code__iconbtn" data-code-new title="New session in this project">＋</button>
        <button type="button" class="rt-code__btn rt-code__iconbtn rt-code__stop" data-code-stop hidden title="Stop the session">■</button>
      </span>
      <button type="button" class="rt-code__btn rt-code__iconbtn rt-code__mmenu" data-code-menu aria-expanded="false" aria-label="More project actions">⋯</button>
      <div class="rt-code__menu" hidden>
        <button type="button" class="rt-code__btn rt-code__menuitem rt-planfirst" data-code-planfirst aria-pressed="false" title="Plan first: for the next message the frontier model writes a plan and acceptance tests before Qwen starts">◍ Plan first</button>
        <button type="button" class="rt-code__btn rt-code__menuitem" data-code-check hidden title="Check: ask the frontier model to review everything this session changed">◍ Check</button>
        <button type="button" class="rt-code__btn rt-code__menuitem" data-code-undoall hidden title="Undo all: revert every file change Qwen made in this session">↶ Undo all</button>
        <button type="button" class="rt-code__btn rt-code__menuitem" data-code-new title="New session in this project">＋ New session</button>
        <button type="button" class="rt-code__btn rt-code__menuitem rt-code__stop" data-code-stop hidden title="Stop the session">■ Stop</button>
      </div>
    </div>
    <div class="rt-git" hidden>
      <section class="rt-git__section rt-git__overview" aria-label="Branch and sync">
        <div class="rt-git__head">
          <div class="rt-git__branchline"><b class="rt-git__branch"></b><span class="rt-git__count"></span></div>
          <button type="button" class="rt-code__btn rt-git__quiet" data-git-refresh aria-label="Refresh changes" title="Refresh changes">↻</button>
        </div>
        <div class="rt-git__sync" hidden>
          <div role="status"><b data-git-sync-status></b><div class="rt-vfy__detail" data-git-sync-time></div></div>
          <div class="rt-git__actions">
            <button type="button" class="rt-code__btn" data-git-fetch hidden>Fetch</button>
            <button type="button" class="rt-code__btn" data-git-workflow="incoming" hidden>Review incoming</button>
            <button type="button" class="rt-code__btn rt-git__quiet" data-git-workflow="upstream" hidden>Set upstream</button>
          </div>
        </div>
        <details class="rt-git__branch-tools">
          <summary>Branch actions</summary>
          <div class="rt-git__acts"><input class="st-input rt-git__newbranch" placeholder="New branch name" aria-label="New branch name" spellcheck="false">
            <button type="button" class="rt-code__btn" data-git-branch>Create branch</button>
          </div>
        </details>
      </section>
      <div class="rt-git__merge" hidden></div>
      <section class="rt-git__section" aria-label="Working tree">
        <div class="rt-git__sectionhead"><h3>Working tree</h3>
          <button type="button" class="rt-code__btn rt-git__commitbtn" data-git-review disabled>Review and commit</button>
        </div>
        <div class="rt-git__files"></div>
        <pre class="rt-git__diff" hidden></pre>
        <div class="rt-vfy__detail" data-git-review-hint role="status" hidden>Select the files you want to commit.</div>
      </section>
      <div class="rt-git__workflows">
        <section class="rt-git__section" aria-label="Publish">
          <h3>Publish</h3><div class="rt-git__actions">
            <button type="button" class="rt-code__btn" data-git-push-review>Review push</button>
            <button type="button" class="rt-code__btn rt-git__quiet" data-git-workflow="pr">Draft pull request</button>
          </div>
        </section>
        <section class="rt-git__section" aria-label="Claude review">
          <h3>Claude review</h3><div class="rt-git__actions">
            <button type="button" class="rt-code__btn" data-review="diff" title="Sends the uncommitted diff to Claude with your Claude account (uses your plan)">Review changes</button>
            <button type="button" class="rt-code__btn rt-git__quiet" data-review="commit" title="Sends the last commit's diff to Claude with your Claude account (uses your plan)">Review last commit</button>
          </div>
        </section>
      </div>
      <div class="rt-git__wts"></div>
      <section class="rt-git__section rt-git__log"></section>
      <section class="rt-git__section rt-git__pushlog"></section>
    </div>
    <div class="rt-code__todos" hidden></div>
    <div class="rt-code__log"></div>
    <div class="rt-code__empty">
      <div class="rt-code__emptytitle">Code mode</div>
      <div>Pick a project folder (or clone one from GitHub). Then ask for changes: Qwen reads and searches the code by itself,
      and every edit and command waits for your Apply / Run click above the message box.</div>
    </div>
    </div>`;
  chat.after(view);
  const log = view.querySelector(".rt-code__log"), empty = view.querySelector(".rt-code__empty");
  // The projects list lives in Strata's own left sidebar (#sidebar), in the same form factor and placement as the
  // chat list. chats-ui.js owns #sidebar-list (it re-renders chats into it and binds clicks to that node), so the
  // projects get their own list beside it; the two swap by mode, and neither node is ever replaced.
  const sidebar = document.getElementById("sidebar");
  const chatList = sidebar && sidebar.querySelector("#sidebar-list");
  const railList = document.createElement("div");
  railList.className = "sidebar-list rt-code__raillist";
  railList.hidden = true;
  if (chatList && chatList.parentNode) chatList.parentNode.insertBefore(railList, chatList.nextSibling);
  const todosEl = view.querySelector(".rt-code__todos");
  let mode = ls.get("mode", "chat"), project = null, sid = ls.get("session", null), rev = 0, running = false, timer = 0;
  let sessionInstance = "", pollRequest = 0;
  let failedRequest = false;
  let used = null, contextBudget = null;
  let pmode = "ask", changes = [], lastDone = 0;
  const modeSel = view.querySelector(".rt-code__modesel"), gitEl = view.querySelector(".rt-git");
  const nodes = new Map();
  const responseParts = new WeakMap();
  const verificationEntries = new WeakMap();
  const designHandoffs = new WeakMap();
  const webSources = new WeakMap();
  const scroller = view.closest(".chat-scroll");
  let projectRequest = 0, railRequest = 0;
  const closingProjects = new Set();

  function setMode(m) {
    const changed = mode !== m;
    mode = m; ls.set("mode", m);
    if (m !== "code" && runDialog.open) runDialog.close();
    if (m !== "code" && gitReviewDialog.open) gitReviewDialog.close();
    if (m !== "code" && gitPushDialog.open) gitPushDialog.close();
    if (m !== "code" && gitWorkflowDialog.open) gitWorkflowDialog.close();
    if (changed) setTimeout(() => W.dispatchEvent(new Event("strata:mode")), 0);
    for (const b of sw.children) b.setAttribute("aria-checked", String(b.dataset.mode === m));
    chat.hidden = m === "code";
    view.hidden = m !== "code";
    const empt = document.getElementById("chat-empty");
    if (empt && m === "code") empt.hidden = true;
    box.placeholder = m === "code" ? (project ? `Ask for a change in ${project.name}…` : "Pick a project first…") : "Ask Alter…";
    // Strata's left sidebar stays put in both modes, same form factor and placement; only the list's contents
    // switch: in Code mode it shows the projects, in Chat mode the chats. #sidebar-list is chats-ui.js's node and
    // its click handler is bound to that node, so we never remove it - we hide it and show the projects list.
    const isCode = m === "code";
    if (chatList) chatList.hidden = isCode;                       // the chat list steps aside
    if (railList) railList.hidden = !isCode;                      // the projects list takes its place
    sidebar?.setAttribute("aria-label", isCode ? "Projects" : "Chats");
    const title = sidebar && sidebar.querySelector(".sidebar-title");
    if (title) title.textContent = isCode ? "Projects" : "Chats";
    const search = sidebar && sidebar.querySelector("#sidebar-search");
    if (search) search.hidden = isCode;                           // chats-ui.js owns it; the project list has its own rows
    if (isCode) loadRail();
    if (isCode && !project) openLast();
    else if (isCode && changed) poll();
  }
  sw.addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) setMode(b.dataset.mode); });

  // ------------------------------------------------------------------ projects and sessions
  async function openProject(path, keepSession, onError = (message) => say("warn", "Could not open the folder", message), designLibrary = false) {
    if (closingProjects.has(path.toLowerCase())) return false;
    const request = ++projectRequest;
    try {
      const next = await api("/agent/open", designLibrary ? {path, design_library: true} : {path});
      if (request !== projectRequest) return;
      const changed = project?.root !== next.root;
      project = next;
      if (changed && gitReviewDialog.open) gitReviewDialog.close();
      if (changed && gitPushDialog.open) gitPushDialog.close();
      if (changed && gitWorkflowDialog.open) gitWorkflowDialog.close();
      if (changed) W.dispatchEvent(new Event("strata:project-changed"));
      W.dispatchEvent(new Event("strata:project-info"));
    } catch (e) { onError(e.message); return false; }
    ls.set("project", project.root);
    view.querySelector(".rt-code__projname").textContent = project.name;
    view.querySelector(".rt-code__proj").title = project.root;
    const g = project.git;
    view.querySelector(".rt-code__meta").innerHTML = E(project.root) +
      (g ? ` · <span class="rt-code__branch">⎇ ${E(g.branch)}</span>${g.changed ? ` · ${g.changed} changed` : " · clean"}` : " · not a git repo") +
      (project.instructions ? ` · reads ${E(project.instructions)}` : "");
    box.placeholder = `Ask for a change in ${project.name}…`;
    const keep = keepSession && project.sessions.some((s) => s.id === sid);
    if (designLibrary) {
      if (!await newSession()) return false;
    } else if (keep) loadSession(sid);
    else if (project.sessions.length) loadSession(project.sessions[0].id);
    else await newSession();
    await loadRail();                              // the rail shows this project open, with its sessions as nodes
    return request === projectRequest;
  }
  async function closeProject(path, trigger) {
    const root = path.toLowerCase();
    if (closingProjects.has(root)) return;
    closingProjects.add(root);
    if (trigger) trigger.disabled = true;
    try {
      await api("/agent/projects/close", {project: path});
      if (project?.root.toLowerCase() === root) {
        ++projectRequest;
        project = null;
        ls.set("project", null);
        running = false;
        changes = [];
        lastPlan = null;
        lastTodos = [];
        pmode = modeSel.value = "ask";
        loadSession(null);
        empty.hidden = false;
        gitEl.hidden = true;
        planOffer(false);
        for (const dialog of [gitReviewDialog, gitPushDialog, gitWorkflowDialog]) {
          if (dialog.open) dialog.close();
        }
        for (const button of view.querySelectorAll("[data-code-stop], [data-code-undoall], [data-code-check]")) button.hidden = true;
        view.querySelector(".rt-code__projname").textContent = "Choose a project";
        view.querySelector(".rt-code__proj").title = "Choose a project folder";
        view.querySelector(".rt-code__meta").textContent = "";
        box.placeholder = "Pick a project first…";
        W.dispatchEvent(new Event("strata:project-changed"));
        W.dispatchEvent(new Event("strata:project-info"));
      }
      await loadRail();
      if (mode === "code" && !trigger?.isConnected) {
        (railList.querySelector(".rt-code__recentprojects [data-rail]") ||
          sidebar?.querySelector(".rt-dock__project") || view.querySelector(".rt-code__proj")).focus();
      }
    } catch (error) {
      say("warn", "Could not close the project", error.message);
    } finally {
      closingProjects.delete(root);
      if (trigger) trigger.disabled = false;
    }
  }

  // ------------------------------------------------------------------ the projects list (in Strata's left sidebar)
  function projectDisplayName(name) {
    const fixture = name.match(/^(alter-.+)-([a-f\d]{32})$/i);
    return fixture ? `${fixture[1]} · ${fixture[2].slice(0, 6)}` : name;
  }
  function railProjectRow(p) {
    const batch = p.name.match(/^(alter-.+?)-(\d{8}-\d{6}|[a-f\d]{32})$/i);
    const title = batch?.[1] || p.name;
    const tag = batch ? (batch[2].includes("-") ? batch[2] : batch[2].slice(0, 6)) : "";
    const parent = p.root.split(/[\\/]/).filter(Boolean).at(-2);
    const meta = [p.git?.branch || parent, tag].filter(Boolean).join(" · ");
    const changed = p.git?.changed || 0;
    return `<div class="rt-code__projectrow"><button type="button" class="rt-code__projrow" data-rail="${E(p.root)}" title="${E(p.root)}">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 6h7l2 3h9v10H3z"/></svg>
      <span class="rt-code__projrowtext"><strong class="rt-code__projrowname">${E(title)}</strong>
      ${meta ? `<span class="rt-code__projrowmeta">${E(meta)}</span>` : ""}</span>
      ${changed ? `<span class="rt-code__projrowchanges" aria-label="${changed} ${changed === 1 ? "change" : "changes"}">${changed}</span>` : ""}
    </button><button type="button" class="st-btn st-btn--icon rt-code__projectclose" data-rail-close="${E(p.root)}"
      aria-label="Close project ${E(title)}" title="Close project">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>
    </button></div>`;
  }
  const sessionDisplayTitle = (title) => !title || title === "New session" ? "Untitled session" : title;
  function railSessions(p) {
    const sessions = (p.sessions || []).map((s) => {
      const title = sessionDisplayTitle(s.title);
      return `<button type="button" class="rt-code__sessionrow" data-session="${E(s.id)}" data-root="${E(p.root)}"
        title="${E(title)}"${s.id === sid ? ' aria-current="true"' : ""}>
        <span class="rt-code__sessionrowname">${E(title)}</span></button>`;
    }).join("");
    return `<section class="rt-code__activeproject" aria-label="Active project sessions">
      <div class="rt-code__railtop">${railProjectRow(p)}</div>
      <div class="rt-code__railheading">Sessions</div>
      <button type="button" class="rt-code__btn rt-code__sessionnew" data-sessionnew="${E(p.root)}"
        title="New session in ${E(p.name)}"><span aria-hidden="true">＋</span> New session</button>
      <div class="rt-code__sessions">${sessions}</div></section>`;
  }
  function renderRail(projects, showOlder) {
    const active = project && projects.find((p) => p.root.toLowerCase() === project.root.toLowerCase());
    const recent = projects.filter((p) => p !== active);
    const visible = recent.slice(0, 4).map(railProjectRow).join("");
    const older = recent.slice(4);
    if (!projects.length) return `<div class="rt-code__note">No projects yet. Open a folder or clone one from GitHub.</div>`;
    return `${active ? railSessions(active) : ""}${recent.length ? `<section class="rt-code__recentprojects" aria-label="Recent projects">
      <div class="rt-code__railheading">Recent projects <span>${recent.length}</span></div>${visible}
      ${older.length ? `<details class="rt-code__olderprojects"${showOlder ? " open" : ""}>
        <summary><span>Show ${older.length} more ${older.length === 1 ? "project" : "projects"}</span><span>Show fewer projects</span></summary>
        ${older.map(railProjectRow).join("")}</details>` : ""}
      </section>` : ""}`;
  }
  async function loadRail() {
    const request = ++railRequest;
    try {
      const d = await api("/agent/projects/list");
      if (request !== railRequest) return;
      railList.innerHTML = renderRail(d.projects, railList.querySelector(".rt-code__olderprojects")?.open);
      markRail();
    } catch (e) {
      if (request === railRequest) railList.innerHTML = `<div class="rt-code__note">The terminal is not running: ${E(e.message)}</div>`;
    }
  }
  function markRail() {
    for (const b of railList.querySelectorAll("[data-rail]")) b.setAttribute("aria-current", String(project && b.dataset.rail.toLowerCase() === project.root.toLowerCase()));
    for (const b of railList.querySelectorAll("[data-session]")) b.setAttribute("aria-current", String(b.dataset.session === sid));
  }
  function updateRailSession(id, title, isRunning) {
    const row = railList.querySelector(`[data-session="${CSS.escape(id)}"]`);
    const label = row?.querySelector(".rt-code__sessionrowname");
    if (!label || !title) return;
    const name = sessionDisplayTitle(title);
    const text = (isRunning ? "● " : "") + name;
    if (label.textContent !== text) label.textContent = text;
    row.title = name;
  }
  async function openLast() {
    const last = ls.get("project", null);
    if (last) openProject(last, true); else pick();
  }
  async function newSession() {
    if (!project) return pick();
    const request = projectRequest;
    try {
      const s = await api("/agent/session/new", {project: project.root});
      if (request !== projectRequest) return;
      loadSession(s.id);
      await loadRail();                             // the new session appears under its project in the rail
      return request === projectRequest;
    } catch (e) {
      if (request === projectRequest) say("warn", "Could not start a new session", e.message);
    }
  }
  function loadSession(id) {
    if (runDialog.open) runDialog.close();
    sid = id; ls.set("session", id); rev = 0; nodes.clear(); log.innerHTML = ""; todosEl.hidden = true;
    sessionInstance = "";
    failedRequest = false;
    used = contextBudget = null;
    markRail();                                    // the rail marks this session under its project
    return poll();
  }

  // The project rail is outside the Code view, so it owns its delegated clicks.
  railList.addEventListener("click", async (event) => {
    if (mode !== "code") return;
    const close = event.target.closest("[data-rail-close]");
    if (close) return closeProject(close.dataset.railClose, close);
    const projectRow = event.target.closest("[data-rail]");
    if (projectRow) return openProject(projectRow.dataset.rail, true);
    const root = project?.root.toLowerCase();
    const session = event.target.closest("[data-session]");
    if (session && session.dataset.root.toLowerCase() === root) return loadSession(session.dataset.session);
    const create = event.target.closest("[data-sessionnew]");
    if (!create || create.disabled || create.dataset.sessionnew.toLowerCase() !== root) return;
    create.disabled = true;
    try { await newSession(); }
    finally { create.disabled = false; }
  });

  // ------------------------------------------------------------------ drawing what the agent does
  const mathRenderer = () => typeof settings !== "undefined" && settings.math ? W.StrataMath : null;
  function md(text) {
    const render = W.StrataRichText?.markdown || W.markdown;
    const math = mathRenderer();
    if (typeof math?.markdown === "function") {
      try {
        const formatted = math.markdown(text, render);
        if (typeof formatted === "string") return formatted;
      } catch (error) { console.warn("Alter Code could not format math", error); }
    }
    return render(text);
  }
  const TOOL = {list_files: ["📂", "List files"], read_file: ["📄", "Read"], read_files: ["📚", "Read files"], search_files: ["🔎", "Search"], code_map: ["🗺", "Code map"], find_symbol: ["🎯", "Find uses"], edit_file: ["✏️", "Edit"],
    check_markdown: ["📄", "Check Markdown"], fix_markdown: ["✏️", "Fix Markdown"],
    stage_design_pattern: ["◇", "Design pattern"],
                write_file: ["📝", "Write"], run_command: ["⌨", "Run"], test_commit: ["⌨", "Test commit"], read_output: ["📜", "Job output"], stop_job: ["⏹", "Stop job"],
                update_todos: ["☑", "Task list"],
                web_search_exa: ["🌐", "Web search"], web_fetch_exa: ["📄", "Read web pages"],
                show_page: ["▣", "Show a page"], design_guide: ["🎨", "Design guide"], price_data: ["📈", "Prices"], compare_options: ["⚖", "Compare options"], make_report: ["📊", "Make a file"], find_files: ["🔎", "Find files"], change_files: ["🗂", "Change files"], pc_settings: ["🎛", "Windows settings"], morning_brief: ["☀", "Morning brief"], read_long: ["📚", "Read a long text"], use_browser: ["🌐", "Use the browser"], use_apps: ["🖱", "Use apps"], computer_result: ["⏳", "Wait for the result"]};
  function toolSummary(e) {
    const a = e.args || {};
    if (typeof a === "string") return a.slice(0, 120);
    return e.commit_test ? `${e.commit_test.slice(0, 10)} · ${a.command}` :
      a.path || a.command || a.task || a.title || a.query || (Array.isArray(a.urls) ? a.urls.join(", ") : "") || (Array.isArray(a.symbols) ? a.symbols.join(", ") : "") || (Array.isArray(a.files) ? a.files.map((f) => f && f.path).join(", ") : "") || a.name || a.pattern || a.job_id || a.run_id || (a.todos ? `${a.todos.length} items` : "") || "";
  }
  function linkFileReferences(bubble) {
    const walker = document.createTreeWalker(bubble, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    while (walker.nextNode()) textNodes.push(walker.currentNode);
    for (const node of textNodes) {
      if (node.parentElement.closest("a, button, pre, math, svg, .katex, .st-code")) continue;
      const text = node.data;
      const inline = node.parentElement.matches("code");
      const pattern = inline ? /^(?<reference>(?<path>.+):(?<line>[1-9]\d*))$/g
        : /(?:^|[\s([{"'“])(?<reference>(?<path>[\w./\\@+-]+\.[\w-]+):(?<line>[1-9]\d*))(?=$|[\s)\]}"'”,.!?;])/g;
      const fragment = document.createDocumentFragment();
      let end = 0;
      for (const match of text.matchAll(pattern)) {
        const {reference, path, line} = match.groups;
        const relative = path.replace(/\\/g, "/");
        if (!Number.isSafeInteger(Number(line)) || relative.startsWith("/") || relative.includes("//") ||
            relative.split("/").includes("..") || /[:\u0000-\u001f<>*?|"`]/.test(relative)) continue;
        const start = match.index + match[0].length - reference.length;
        fragment.append(text.slice(end, start));
        const button = document.createElement("button");
        button.type = "button";
        button.className = "rt-c__file-link";
        button.textContent = reference;
        button.dataset.codeFile = relative;
        button.dataset.codeLine = line;
        button.title = `Open ${relative}, line ${line}`;
        fragment.append(button);
        end = start + reference.length;
      }
      if (end) {
        fragment.append(text.slice(end));
        node.replaceWith(fragment);
      }
    }
  }

  function draw(e) {
    let el = nodes.get(e.id);
    const fresh = !el;
    if (fresh) { el = document.createElement("div"); nodes.set(e.id, el); log.append(el); }
    if (e.kind === "user") {
      el.className = "rt-c rt-c--user" + (e.queued ? " rt-c--queued" : "");
      el.innerHTML = `<div class="rt-c__bubble"></div>${e.queued ? `<div class="rt-c__queued">Queued: Qwen reads this before its next step</div>` : ""}`;
      el.firstChild.textContent = e.text;
    } else if (e.kind === "assistant") {
      const streaming = e.status === "streaming";
      el.className = "rt-c rt-c--ai" + (streaming ? " rt-c--live" : "");
      let response = responseParts.get(el);
      if (!response) {
        el.innerHTML = `<span class="rt-c__thinking" hidden>Waiting for output…</span>
          <details class="rt-c__reason" hidden><summary>Thinking</summary><div></div></details>
          <div class="st-bubble rt-c__md"></div>`;
        response = {bubble: el.querySelector(".rt-c__md")};
        responseParts.set(el, response);
      }
      const {bubble} = response;
      const timing = el.querySelector(".rt-c__thinking");
      const thought = el.querySelector(".rt-c__reason");
      timing.hidden = !streaming || !!(e.text || e.reasoning);
      thought.hidden = !e.reasoning;
      if (e.reasoning && thought.lastElementChild.textContent !== e.reasoning) thought.lastElementChild.textContent = e.reasoning;
      el.hidden = !streaming && !(e.text || e.reasoning || e.files?.length);
      const text = e.text || "";
      const renderer = mathRenderer();
      const changed = response.text !== text || response.math !== renderer;
      const settled = response.streaming && !streaming;
      if (changed) {
        const html = md(text);
        if (W.StrataRichLive) W.StrataRichLive.morph(bubble, html);
        else bubble.innerHTML = html;
        bubble.classList.remove("rt-c--plain");
        response.math = renderer;
      }
      bubble.classList.toggle("cursor", streaming && !!text);
      response.text = text;
      response.files = e.files;
      response.streaming = streaming;
      try { renderer?.hydrate?.(bubble); }
      catch (error) { console.warn("Alter Code could not display math", error); }
      W.StrataRichLive?.enhance(el, bubble, response);
      if (!streaming && (changed || settled)) linkFileReferences(bubble);
    } else if (e.kind === "files") {
      el.className = "rt-c";
      W.StrataRichLive?.deliverablesAtEnd?.(el, {files: e.files});
    } else if (e.kind === "tool" && e.name === "delegate") {
      el.hidden = true;                                  // the helper's own card shows this step
    } else if (e.kind === "tool") {
      if (e.status === "done" && /(?:^|__)web_(?:search|fetch)_exa$/.test(e.name)) {
        webSources.set(el, W.StrataRichLive?.citedWebUrls([e]) || new Set());
      } else {
        webSources.delete(el);
      }
      const [icon, label] = TOOL[e.name] || ["🔧", e.name];
      const exit = e.project_command && Number.isInteger(e.outcome?.exit_code) ? `Exit ${e.outcome.exit_code}` : "";
      const st = e.outcome_unknown ? "Outcome unknown" : e.status === "stopped" ? "Stopped" : exit || ({running: "…", done: "✓", error: "✗"}[e.status] || "");
      const open = el.querySelector("details")?.open ?? Boolean(e.project_command);
      el.className = `rt-c rt-c--tool rt-c--${e.status}${e.project_command ? " rt-c--project-command" : ""}`;
      el.dataset.activityId = e.id;
      el.dataset.activityStatus = e.status;
      const args = typeof e.args === "string" ? e.args : JSON.stringify(e.args, null, 1);
      const transcript = e.outcome?.transcript_id;
      designHandoffs.set(el, e.status === "done" ? e.design_handoff : null);
      el.innerHTML = `<details${open ? " open" : ""}><summary><span class="rt-c__icon">${icon}</span><b>${E(label)}</b>
        <span class="rt-c__sum">${E(toolSummary(e))}</span><span class="rt-c__st">${st}</span></summary>
        <div class="rt-c__detail">${e.name === "edit_file" || e.name === "write_file" ? "" : `<pre class="rt-c__args">${E(args).slice(0, 4000)}</pre>`}
        ${e.result ? `<pre class="rt-c__res">${E(e.result)}</pre><button type="button" class="rt-c__expand" data-code-expand>⤢ Show all</button>` : ""}
        ${transcript ? `<button type="button" class="rt-c__expand" data-code-transcript="${E(transcript)}">Download full output</button>` : ""}</div></details>
        ${e.change ? `<button type="button" class="rt-c__undo" data-code-undo="${E(e.change)}">↶ Undo</button>` : ""}
        ${designHandoffs.get(el) ? '<button type="button" class="rt-c__evidence-link" data-code-design-handoff>Open in design library</button>' : ""}`;
      if (e.change) el.dataset.change = e.change;
    } else if (e.kind === "verification") {
      drawVerification(el, e);
    } else if (e.kind === "interruption") {
      el.className = "rt-c rt-c--interruption";
      const actions = e.actions.map((a) => `<li><code>${E(a.action || a.tool)}</code> · Outcome unknown</li>`).join("");
      el.innerHTML = `<strong>Interrupted</strong>
        <div>The terminal host restarted before this task finished.</div>
        <div>${e.edits.length ? `Last recorded edit · <code>${E(e.edits[0])}</code>` : "No edit was recorded for this task."}</div>
        ${actions ? `<ul>${actions}</ul>` : ""}
        ${e.status === "open" ? `<button type="button" class="rt-code__btn" data-code-resume="${E(e.id)}">Resume task</button>` :
          e.status === "resumed" ? "<div>Resumed</div>" : ""}`;
    } else if (e.kind === "frontier") {
      drawFrontier(el, e);
    } else if (e.kind === "handoff") {
      el.className = "rt-c rt-handoff";
      el.innerHTML = (e.plan ? `<div class="rt-handoff__head">↓ <b>Plan handed to Qwen</b> <span>${e.issues.length} step(s)</span></div>`
        : e.falsify ? `<div class="rt-handoff__head">↓ <b>Falsification tests for Qwen</b> <span>${e.issues.length} check(s) that would fail if the change were wrong</span></div>`
        : e.rescue ? `<div class="rt-handoff__head">↓ <b>Hint for Qwen</b> <span>${e.memory ? "reused from Alter's memory (free)" : "from the frontier model"}</span></div>`
        : `<div class="rt-handoff__head">↓ <b>Handed to Qwen</b> <span>${e.issues.length} issue(s) · round ${e.round} of 2</span></div>`) +
        e.issues.map((i) => `<div class="rt-handoff__item">${e.rescue || e.plan ? (e.plan ? i.id + ". " : "") : `<span class="rt-sev rt-sev--${E(i.severity)}">${E(SEV[i.severity] || i.severity)}</span> `}${E(i.file ? i.file + ": " : "")}${E(i.text)}</div>`).join("");
    } else if (e.kind === "agent") {
      const icon = {explore: "🔍", plan: "📋", worker: "🛠"}[e.agent] || "🤖";
      const open = el.querySelector("details")?.open ?? (e.status === "running");
      el.className = `rt-c rt-c--agent rt-c--${e.status}`;
      el.dataset.activityId = e.id;
      el.dataset.activityStatus = e.status;
      el.dataset.child = e.child; el.dataset.root = e.root || "";
      el.innerHTML = `<details${open ? " open" : ""}><summary><span class="rt-c__icon">${icon}</span><b>${E(e.agent[0].toUpperCase() + e.agent.slice(1))} helper</b>
        <span class="rt-c__sum">${E(e.title)}${e.branch ? ` · ⎇ ${E(e.branch)}` : ""}</span><span class="rt-c__st">${{running: "…", done: "✓", error: "✗"}[e.status] || ""}</span></summary>
        <div class="rt-agent__steps"></div>${e.result ? `<div class="st-bubble rt-agent__report"></div>` : ""}</details>`;
      if (e.result) el.querySelector(".rt-agent__report").innerHTML = md(e.result);
      childPoll(el, e.status === "running");
    } else if (e.kind === "review") {
      el.className = `rt-c rt-c--review rt-c--${e.status}`;
      el.innerHTML = `<div class="rt-review__head">🧑‍⚖️ <b>Claude review</b> <span>${E({diff: "of the changes", commit: "of the last commit", plan: "of the plan", worktree: "of a worker's branch"}[e.what] || "")}</span>
        <span class="rt-c__st">${{running: "asking Claude…", done: "", error: "failed"}[e.status] || ""}</span></div>
        <div class="st-bubble rt-review__body"></div>
        ${e.status === "done" ? `<button type="button" class="rt-code__btn" data-review-apply="${E(e.id)}">Ask Qwen to address this review</button>` : ""}`;
      el.querySelector(".rt-review__body").innerHTML = e.text ? md(e.text) : "";
      el.dataset.reviewText = e.text || "";
    } else if (e.kind === "error") {
      el.className = "rt-c rt-c--error";
      el.innerHTML = `<strong>Request failed</strong><div>${E(e.text)}</div>${e.restore_request ?
        `<button type="button" class="rt-code__btn rt-restore-prompt" data-code-restore="${E(e.restore_request)}">Restore prompt</button>` : ""}`;
    } else {
      el.className = e.kind === "note" && e.text === "Stopped." ? "rt-c rt-c--note rt-c--stopped" : "rt-c rt-c--note";
      el.textContent = e.text;
    }
  }
  function drawEntries(entries) {
    for (const entry of entries) {
      if (entry.kind === "user" && !entry.queued) failedRequest = false;
      else if (entry.kind === "error") failedRequest = true;
      try {
        draw(entry);
      } catch (error) {
        // A reply can fail to format. Keep processing the saved checks and later entries in the same batch.
        console.warn("Alter Code could not render a session entry", entry.kind, error);
        const el = nodes.get(entry.id);
        if (!el) continue;
        el.hidden = false;
        const answer = entry.kind === "assistant" && el.querySelector(".rt-c__md");
        if (answer) {
          answer.classList.add("rt-c--plain");
          answer.textContent = entry.text || "This reply could not be displayed.";
        } else {
          el.className = "rt-c rt-c--note rt-c--plain";
          el.textContent = entry.text || "This Code entry could not be displayed.";
        }
      }
    }
  }
  const VERIFICATION_LABELS = {
    passed: "Passed", failed: "Failed", not_run: "Not run", skipped: "Skipped", incomplete: "Unconfirmed",
    earlier: "Earlier version reviewed", findings: "Findings", reviewed: "Reviewed",
    met: "Reported met", confirmed: "Confirmed by terminal", finding: "Finding"
  };
  const checkBadge = (status, label = VERIFICATION_LABELS[status] || status) =>
    `<span class="rt-vfy__status rt-vfy__status--${E(status)}">${E(label)}</span>`;
  function verificationOutcome(status) {
    if (status === "not_run" || status === "skipped") return "skipped";
    return status === "passed" || status === "failed" ? status : "incomplete";
  }

  function markdownActions(file, check, card) {
    if (!/\.m(?:d|arkdown)$/i.test(file.path)) return "";
    const issues = (check.issues || []).filter((issue) => Number.isInteger(issue.line) && issue.line > 0);
    const reports = issues.map((issue) => `<li>
      <button type="button" class="rt-c__file-link" data-code-file="${E(file.path)}" data-code-line="${issue.line}"
        aria-label="Open ${E(file.path)} at line ${issue.line}">Line ${issue.line}</button>
      <code>${E(issue.rule)}</code> ${E(issue.message)}
    </li>`).join("");
    return `${reports ? `<ul class="rt-vfy__markdown-issues">${reports}</ul>` : ""}
      <div class="rt-vfy__markdown-actions">
        ${check.fixable ? markdownButton("fix", "Fix Markdown", file.path, card) : ""}
        ${markdownButton("check", check.name === "Markdown" && check.status !== "not_run" ? "Recheck Markdown" : "Check Markdown", file.path, card)}
      </div>`;
  }

  function markdownButton(action, label, path, card) {
    return `<button type="button" class="rt-code__btn" data-code-markdown="${action}"
      data-markdown-path="${E(path)}" data-markdown-card="${E(card)}">${label}</button>`;
  }

  function drawVerification(el, e) {
    el.className = "rt-c rt-c--verification";
    verificationEntries.set(el, e);
    const files = (e.files || []).map((file) => ({
      ...file,
      checks: file.checks?.length ? file.checks : [{name: "No checker available", status: "not_run"}],
    }));
    const tests = e.tests || [];
    const review = e.review || {status: "not_run", detail: "No request review was recorded."};
    const counts = {failed: 0, passed: 0, skipped: 0, incomplete: 0};
    for (const result of [...files.flatMap((file) => file.checks), ...tests]) {
      counts[verificationOutcome(result.status)]++;
    }
    const summary = Object.entries(counts).filter(([, count]) => count).map(([state, count]) =>
      `<li>${checkBadge(state, `${count} ${VERIFICATION_LABELS[state].toLowerCase()}`)}</li>`).join("");

    const testRows = tests.map((test, index) => {
      const meta = [test.phase, Number.isInteger(test.exit) ? `Exit ${test.exit}` : "",
        Number.isInteger(test.count) ? `${test.count} ${test.count === 1 ? "test" : "tests"} reported` : ""].filter(Boolean);
      return `<li class="rt-vfy__result" data-vfy-test-row="${index}">
        ${checkBadge(verificationOutcome(test.status))}
        <div class="rt-vfy__result-main">
          <code title="${E(test.cwd || "")}">${E(test.command)}</code>
          ${meta.length ? `<div class="rt-vfy__detail">${meta.map(E).join(" · ")}</div>` : ""}
          ${test.detail ? `<div class="rt-vfy__reason">${E(test.detail)}</div>` : ""}
          ${test.tracked ? `<div class="rt-vfy__files" data-vfy-files="${E(test.id)}" hidden></div>` : ""}
          ${test.transcript ? `<button type="button" class="rt-c__expand" data-code-transcript="${E(test.transcript)}">Download test output</button>` : ""}
        </div>
      </li>`;
    }).join("");
    const fileRows = files.flatMap((file) => file.checks.map((check) => `<li class="rt-vfy__result">
      ${checkBadge(verificationOutcome(check.status))}
      <div class="rt-vfy__result-main">
        <code>${E(file.path)}</code><div class="rt-vfy__detail">${E(check.name)}</div>
        ${check.detail ? `<pre class="rt-vfy__reason">${E(check.detail)}</pre>` : ""}
        ${markdownActions(file, check, e.id)}
      </div>
    </li>`)).join("");
    const requirements = (review.requirements || []).map((r) => `<li>${E(r.text)} ${checkBadge(r.status)}</li>`).join("");
    const findings = (review.findings || []).map((finding) => `<li>${E(finding)}</li>`).join("");
    const wasOpen = el.querySelector(".rt-vfy__review")?.open;
    const shortened = e.test_runs > tests.length || e.file_count > files.length;
    el.innerHTML = `<header class="rt-vfy__head">
        <h3 class="rt-vfy__heading">Verification</h3>
        ${summary ? `<ul class="rt-vfy__summary" aria-label="Recorded file checks and test runs">${summary}</ul>` : ""}
      </header>
      ${e.awaits_rerun ? '<div class="rt-vfy__notice">No test command recorded after the last edit.</div>' : ""}
      ${shortened ? '<div class="rt-vfy__detail rt-vfy__scope">Counts cover the results shown below.</div>' : ""}
      <section class="rt-vfy__stage">
        <h4>Project tests</h4>
        ${testRows ? `<ul class="rt-vfy__results">${testRows}</ul>` : '<div class="rt-vfy__detail">No test command recorded in this run.</div>'}
        ${e.test_runs > tests.length ? `<div class="rt-vfy__detail">Showing ${tests.length} of ${E(e.test_runs)} recorded commands.</div>` : ""}
      </section>
      <section class="rt-vfy__stage">
        <h4>File checks</h4>
        ${fileRows ? `<ul class="rt-vfy__results">${fileRows}</ul>` : '<div class="rt-vfy__detail">No Code edits recorded in this run.</div>'}
        ${e.file_count > files.length ? `<div class="rt-vfy__detail">Showing ${files.length} of ${E(e.file_count)} edited files.</div>` : ""}
      </section>
      <section class="rt-vfy__stage">
        <div class="rt-vfy__review-head"><h4>Local request review</h4>
          ${checkBadge(review.status === "not_run" ? "skipped" : review.status || "incomplete")}</div>
        ${review.detail ? `<div class="rt-vfy__detail">${E(review.detail)}</div>` : ""}
        ${Number.isInteger(review.inputs) && review.inputs > 0 ? `<div class="rt-vfy__detail">${review.inputs} suggested cases to check.</div>` : ""}
        ${requirements || findings ? `<details class="rt-vfy__review"${wasOpen ? " open" : ""}><summary>Review details</summary>
          ${requirements ? `<ul>${requirements}</ul>` : ""}${findings ? `<b>Findings</b><ul>${findings}</ul>` : ""}
        </details>` : ""}
      </section>`;
  }
  function updateTestFiles(state) {
    for (const el of log.querySelectorAll("[data-vfy-files]")) {
      if (!running) {
        el.hidden = el.dataset.vfyFiles !== state?.id;
        if (!el.hidden) {
          const summary = JSON.stringify(state);
          if (el.dataset.summary !== summary) {
            el.dataset.summary = summary;
            const names = (paths) => paths.map((path) => `<code>${E(path)}</code>`).join(", ");
            const warnings = [
              state.changed.length ? `<div><b>Files changed since this test passed</b> · ${names(state.changed)}</div>` : "",
              state.during.length ? `<div><b>Files changed during this test</b> · ${names(state.during)}</div>` : "",
              state.unavailable.length ? `<div><b>File comparison unavailable</b> · ${names(state.unavailable)}</div>` : "",
            ].filter(Boolean);
            el.classList.toggle("rt-vfy__notice", warnings.length > 0);
            el.innerHTML = warnings.length ? warnings.join("") +
              `<button type="button" class="rt-code__btn" data-code-rerun="${E(state.id)}">Re-run tests</button>` :
              `<div>Tracked files unchanged · ${names(state.paths)}</div>`;
          }
        }
      }
      const button = el.querySelector("[data-code-rerun]");
      if (button) button.disabled = running || pmode === "plan" || button.dataset.requesting === "1";
    }
  }
  function updateActivity() {
    W.StrataRichLive?.activity(log, (row) => {
      // Deliberate project runs remain standalone for their test output.
      if (!row.dataset.activityId || row.classList.contains("rt-c--project-command") || designHandoffs.get(row)) return null;
      const label = [row.querySelector("summary b")?.textContent, row.querySelector(".rt-c__sum")?.textContent].filter(Boolean).join(" ");
      return {id: row.dataset.activityId, status: row.dataset.activityStatus, label};
    });
  }

  function updateReplyActions() {
    const candidates = [];
    const verifications = new Map();
    const sourcesByReply = new Map();
    let requestSources = new Set();
    let last = null;
    for (const row of log.children) {
      const response = responseParts.get(row);
      if (row.matches(".rt-c--user:not(.rt-c--queued), .rt-c--project-command")) {
        if (last) candidates.push(last);
        requestSources = new Set();
        last = null;
      } else if (response) {
        if (response.text?.trim() && !response.streaming) {
          last = row;
          sourcesByReply.set(row, requestSources);
        }
        else if (response.streaming) last = null;
      } else if (last && verificationEntries.has(row)) {
        verifications.set(last, verificationEntries.get(row));
      } else if (row.matches(".rt-c--tool, .rt-c--agent, .rt-c--error, .rt-c--interruption, .rt-c--stopped")) {
        for (const url of webSources.get(row) || []) requestSources.add(url);
        last = null;
      }
    }
    if (last && !running) candidates.push(last);
    const eligible = new Set(candidates);
    for (const row of log.querySelectorAll(".rt-c--ai")) {
      const response = responseParts.get(row);
      if (!response) continue;
      const verification = verifications.get(row);
      if (response.verification !== verification) {
        response.verification = verification;
        row.querySelector(".rt-c__evidence")?.remove();
        if (verification) {
          const evidence = document.createElement("div");
          evidence.className = "rt-c__evidence";
          const tests = verification.tests || [];
          const target = `data-code-verification="${E(verification.id)}"`;
          evidence.innerHTML = tests.length ? `<b>Verification</b><ul>${tests.map((test, index) =>
            `<li><button type="button" class="rt-c__evidence-link" ${target} data-code-test-index="${index}">
              <strong>${E(VERIFICATION_LABELS[verificationOutcome(test.status)])}</strong> <code>${E(test.command)}</code>
              ${test.phase ? `<span>${E(test.phase)}</span>` : ""}</button></li>`).join("")}</ul>`
            : `<button type="button" class="rt-c__evidence-link" ${target}>View verification</button>`;
          row.insertBefore(evidence, row.querySelector(":scope > .rt-created"));
        }
      }
      if (eligible.has(row)) W.StrataRichLive?.renderSources(row, response.bubble, sourcesByReply.get(row));
      else W.StrataRichLive?.clearSources(row);
      W.StrataRichLive?.deliverablesAtEnd?.(row, {
        files: response.streaming ? [] : response.files,
        chapter: eligible.has(row) ? response : null,
      });
    }
  }
  // ------------------------------------------------------------------ the frontier status bar (M3)
  const SEV = {bug: "Bug", test_gap: "Test gap", risk: "Risk", style: "Style"};
  const FST = {waiting: ["live", "Waiting for Qwen to finish"], preparing: ["live", "Preparing"], reviewing: ["live", "Reviewing"],
               fixing: ["live", "Qwen is fixing"], pass: ["ok", "Passed"], needs_changes: ["warn", "Needs changes"],
               falsifying: ["live", "Passed; running the reviewer's falsification tests"],
               decide: ["warn", "Needs your decision"], done: ["ok", "Done"], skipped: ["off", "Skipped"], not_run: ["off", "Not checked"],
               error: ["bad", "Failed"]};
  const tickers = new Map();
  const TST = {passed: ["ok", "✓ passing"], failed: ["bad", "✗ failing"], "not run": ["off", "not run yet"]};
  function planHtml(p) {
    return `<div class="rt-fe__sec">Steps</div><ol class="rt-fe__steps-ol">${p.steps.map((x) => `<li>${E(x)}</li>`).join("")}</ol>
      ${p.risks && p.risks.length ? `<div class="rt-fe__sec">Risks</div><ul class="rt-fe__steps-ol">${p.risks.map((x) => `<li>${E(x)}</li>`).join("")}</ul>` : ""}
      ${p.tests && p.tests.length ? `<div class="rt-fe__sec">Acceptance tests${p.test_command ? ` · <span class="rt-mono">${E(p.test_command)}</span>` : ""}</div>` +
        p.tests.map((t) => { const [k, l] = TST[t.status] || ["off", t.status]; return `<div class="rt-fe__test"><span class="rt-mono">${E(t.path)}</span> <span class="rt-fe__tst rt-fe__tst--${k}">${E(l)}</span><div class="rt-fe__fix">${E(t.covers)}</div></div>`; }).join("") +
        (p.edited ? `<div class="rt-fe__why">Qwen edited the acceptance tests; the final check looks at whether it weakened them.</div>` : "")
        : p.done_when ? `<div class="rt-fe__sec">Done when</div><div>${E(p.done_when)}</div>` : ""}`;
  }
  function drawFrontier(el, e) {
    const [tone, label] = FST[e.status] || ["off", e.status];
    if (e.status === "skipped" && /No code changes/.test(e.now || "")) { el.hidden = true; return; }
    el.hidden = false;
    if (e.status === "decide" && el.dataset.autoopened !== "1") { el.dataset.autoopened = "1"; el.dataset.open = "1"; }   // opens itself once
    const wasOpen = el.dataset.open === "1";
    const model = (e.model || "").split("/").pop();
    const prov = {openrouter: "OpenRouter", anthropic: "Claude API", claude_cli: "Claude plan"}[e.provider] || "";
    const money = e.cost ? (e.cost < 0.01 ? "$" + e.cost.toFixed(4) : "$" + e.cost.toFixed(2)) : "";
    const lines = (e.log || []).map((l) => `${l.who}: ${l.text}`);
    const live = tone === "live";
    const issuesAll = e.issues || [];
    const disputed = e.disputed || [];
    const issueRow = (i, decide) => `<div class="rt-fe__iss"><span class="rt-sev rt-sev--${E(i.severity)}">${E(SEV[i.severity] || i.severity)}</span>
        <div><div>${i.file ? `<span class="rt-mono">${E(i.file)}${i.line ? ":" + E(i.line) : ""}</span> ` : ""}${E(i.problem)}</div>
        ${i.fix ? `<div class="rt-fe__fix">Fix: ${E(i.fix)}</div>` : ""}${i.reason ? `<div class="rt-fe__why">Qwen disagrees: ${E(i.reason)}</div>` : ""}
        ${i.state && i.state !== "open" ? `<div class="rt-fe__state">${E({worked_on: "Qwen worked on it", disputed: "Disputed", kept: "You kept it as is", applied: "Fix applied"}[i.state] || i.state)}</div>` : ""}
        ${decide && (i.state === "disputed" || i.state === "open") ? `<div class="rt-fe__btns"><button type="button" class="rt-code__btn" data-fe-decide="apply" data-fe="${E(e.id)}" data-issue="${i.id}">Apply fix</button>
          <button type="button" class="rt-code__btn" data-fe-decide="keep" data-fe="${E(e.id)}" data-issue="${i.id}">Keep as is</button></div>` : ""}</div></div>`;
    el.className = `rt-c rt-fe rt-fe--${tone}`;
    el.innerHTML = `<div class="rt-fe__bar">
        <span class="rt-fe__dot"></span><span class="rt-fe__chip">${E(model || "Frontier")}${prov ? " · " + E(prov) : ""}</span>
        <b class="rt-fe__what">${E(e.purpose === "plan" ? "Plan" : e.purpose === "rescue" ? "Help when stuck" : e.round > 1 ? "Re-check" : "Final check")}</b>
        <span class="rt-fe__tick"><span class="rt-fe__line">${E(live ? (e.now || label) : (e.status === "pass" ? "✓ " + (e.summary || "Passed") : e.now || label))}</span></span>
        <span class="rt-fe__cost">${money}</span>
        <button type="button" class="rt-fe__tg" data-fe-toggle aria-label="${wasOpen ? "Hide details" : "Show details"}">${wasOpen ? "▾" : "▴"}</button></div>
      <div class="rt-fe__det"${wasOpen ? "" : " hidden"}>
        <div class="rt-fe__steps">${["Packed", "Sent", "Verdict", "Fix", "Re-check"].map((x, k) => {
          const st = e.status, r = e.round || 0;
          const done = k === 0 ? st !== "waiting" : k === 1 ? ["reviewing", "pass", "needs_changes", "fixing", "decide", "done"].includes(st) || r > 1
            : k === 2 ? ["pass", "needs_changes", "fixing", "decide", "done"].includes(st) || r > 1 : k === 3 ? r > 1 || st === "fixing" : k === 4 ? r > 1 && st !== "reviewing" : false;
          return `<span class="rt-fe__step${done ? " rt-fe__step--done" : ""}">${done ? "✓ " : ""}${x}</span>`; }).join("")}</div>
        ${e.summary ? `<div class="rt-fe__sum">${E(e.summary)}</div>` : ""}
        ${e.plan ? planHtml(e.plan) : ""}
        ${(e.lessons || []).length ? `<div class="rt-fe__sec">Lessons</div>` + e.lessons.map((l) => `<div class="rt-fe__lesson"><span class="rt-fe__lchip">${l.active ? "Saved as lesson" : "Lesson candidate"}</span> ${E(l.text)}</div>`).join("") : ""}
        ${issuesAll.length ? `<div class="rt-fe__sec">Issues${e.round > 1 ? " (round " + e.round + ")" : ""}</div>` + issuesAll.map((i) => issueRow(i, e.status === "decide")).join("") : ""}
        ${disputed.length ? `<div class="rt-fe__sec">Qwen disagreed</div>` + disputed.map((i) => issueRow(i, true)).join("") : ""}
        ${(e.counterexamples || []).length ? `<div class="rt-fe__sec">Counterexamples the judge built</div>` + e.counterexamples.map((c) =>
          `<div class="rt-fe__cx"><code>${E(c.input)}</code> → expected <code>${E(c.expected)}</code>${c.actual ? `, but ${E(c.actual)}` : ""}</div>`).join("") : ""}
        ${(e.assumptions || []).length ? `<div class="rt-fe__sec">Would be wrong if</div>` + e.assumptions.map((a) => `<div class="rt-fe__cx">${E(a)}</div>`).join("") : ""}
        ${(e.falsify || []).length ? `<div class="rt-fe__sec">Falsification tests</div>` + e.falsify.map((t) => `<pre class="rt-fe__ft">${E(t)}</pre>`).join("") : ""}
        <div class="rt-fe__sec">Activity</div>
        <div class="rt-fe__log">${(e.log || []).map((l) => `<div><span>${new Date(l.t * 1000).toLocaleTimeString()}</span> <b>${E(l.who)}</b> ${E(l.text)}</div>`).join("") || "<div>Waiting…</div>"}</div>
        <div class="rt-fe__foot">${(e.sent || []).map((id, k) => `<button type="button" class="rt-code__btn" data-fe-sent="${E(id)}">See exactly what was sent${(e.sent || []).length > 1 ? " (" + (k + 1) + ")" : ""}</button>`).join(" ")}
          ${e.tokens_in ? `<span class="rt-fe__tok">${e.tokens_in} in · ${e.tokens_out} out · ${money}</span>` : ""}</div>
      </div>`;
    el.dataset.feId = e.id;
    // the rolling line: cycle the activity while it works
    clearInterval(tickers.get(e.id));
    if (live && lines.length > 1) {
      let k = lines.length - 1;
      tickers.set(e.id, setInterval(() => {
        const span = el.querySelector(".rt-fe__line"); if (!span) return;
        k = (k + 1) % lines.length; span.classList.add("rt-fe__line--out");
        setTimeout(() => { span.textContent = lines[k]; span.classList.remove("rt-fe__line--out"); }, 250);
      }, 2200));
    }
  }
  const childState = new Map();      // child id -> {rev, timer}
  async function childPoll(el, live) {
    const id = el.dataset.child, st = childState.get(id) || {rev: 0, entries: new Map()};
    childState.set(id, st);
    clearTimeout(st.timer);
    const det = el.querySelector("details");
    if (!det || (!det.open && !live)) { if (det) det.addEventListener("toggle", () => childPoll(el, false), {once: true}); return; }
    try {
      const d = await api(`/agent/session?id=${encodeURIComponent(id)}${project ? "&project=" + encodeURIComponent(project.root) : ""}&since=0`);
      const box = el.querySelector(".rt-agent__steps");
      if (box) box.innerHTML = d.entries.filter((x) => x.kind === "tool").map((x) => {
        const [ic, lb] = TOOL[x.name] || ["🔧", x.name];
        return `<div class="rt-agent__step rt-c--${E(x.status)}">${ic} <b>${E(lb)}</b> <span>${E(toolSummary(x))}</span> <i>${{running: "…", done: "✓", error: "✗"}[x.status] || ""}</i></div>`;
      }).join("") || `<div class="rt-agent__step">Starting…</div>`;
      if (d.running) st.timer = setTimeout(() => childPoll(el, true), 1000);
    } catch (e) { st.timer = setTimeout(() => childPoll(el, live), 3000); }
  }
  let lastTodos = [], lastPlan = null;
  function drawTodos(t) {
    lastTodos = t || [];
    todosEl.hidden = !t || !t.length;
    if (!t || !t.length) return;
    const mark = {done: "☑", in_progress: "▶", pending: "☐"};
    todosEl.innerHTML = `<div class="rt-code__todotitle">Tasks · ${t.filter((x) => x.status === "done").length}/${t.length}</div>` +
      t.map((x) => `<div class="rt-todo rt-todo--${E(x.status)}">${mark[x.status] || "☐"} ${E(x.text)}</div>`).join("");
  }
  async function poll() {
    clearTimeout(timer);
    if (!sid || mode !== "code") { timer = setTimeout(poll, 2000); return; }
    const request = ++pollRequest;
    try {
      const d = await api(`/agent/session?id=${encodeURIComponent(sid)}&since=${rev}&instance=${encodeURIComponent(sessionInstance)}${project ? "&project=" + encodeURIComponent(project.root) : ""}`);
      if (d.id !== sid || request !== pollRequest) return;
      if ((sessionInstance && d.instance !== sessionInstance) || d.rev < rev) {
        nodes.clear(); log.innerHTML = ""; failedRequest = false;
      }
      sessionInstance = d.instance || "";
      const follow = scroller && scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop <= 32;
      drawEntries(d.entries);
      rev = d.rev;
      drawTodos(d.todos);
      const wasRunning = running;
      running = d.running;
      for (const button of view.querySelectorAll("[data-code-stop]")) button.hidden = !running;
      for (const button of log.querySelectorAll("[data-code-resume]")) button.disabled = running;
      for (const button of log.querySelectorAll("[data-code-markdown]")) button.disabled = running || Boolean(button.dataset.requesting);
      for (const button of log.querySelectorAll("[data-code-design-handoff]")) button.disabled = running;
      pmode = d.mode || "ask"; if (document.activeElement !== modeSel) modeSel.value = pmode;
      updateTestFiles(d.test_files);
      changes = d.changes || [];
      view.querySelector("[data-code-undoall]").hidden = !changes.some((c) => !c.undone);
      view.querySelector("[data-code-check]").hidden = running || !changes.some((c) => !c.undone);
      lastPlan = d.plan || null;
      view.querySelector("[data-code-planfirst]").setAttribute("aria-pressed", String(!!d.plan_next));
      for (const el of log.querySelectorAll("[data-change]")) {
        const c = changes.find((x) => x.id === el.dataset.change);
        const b = el.querySelector("[data-code-undo]");
        if (b && c && c.undone) { b.disabled = true; b.textContent = "Undone"; }
      }
      updateActivity();
      updateReplyActions();
      if (follow) scroller.scrollTop = scroller.scrollHeight;
      used = typeof d.used === "number" ? d.used : used;
      contextBudget = d.context_budget || null;
      planOffer(!running && pmode === "plan" && [...log.querySelectorAll(".rt-c--ai .rt-c__md")].some((x) => x.textContent.trim()));
      if (!gitEl.hidden && ((wasRunning && !running) || d.entries.some((e) => e.commit_test && e.status === "running"))) gitLoad();
      empty.hidden = log.children.length > 0;
      updateRailSession(sid, d.title, d.running);
    } catch (e) { /* the terminal host may be starting */ }
    if (request === pollRequest) timer = setTimeout(poll, running ? 400 : 3000);
  }

  // ------------------------------------------------------------------ sending (the message box, in Code mode)
  async function requestTestRerun(target) {
    await api("/agent/project-commands", {...target, id: "rerun"});
    if (target.session === sid && mode === "code") {
      running = true;
      poll();
    }
  }

  async function rerunTests(button) {
    if (running || button.disabled || mode !== "code" || !project || !sid) return;
    button.dataset.requesting = "1";
    button.disabled = true;
    try {
      await requestTestRerun({session: sid, project: project.root, test: button.dataset.codeRerun});
    } catch (e) {
      say("warn", "Could not request approval", e.message);
      button.disabled = false;
    } finally { delete button.dataset.requesting; }
  }

  async function runMarkdownAction(button) {
    if (running || button.disabled || mode !== "code" || !project || !sid) return;
    const target = {project: project.root, session: sid, card: button.dataset.markdownCard,
      path: button.dataset.markdownPath, action: button.dataset.codeMarkdown};
    button.dataset.requesting = "1";
    button.disabled = true;
    try {
      await api("/agent/markdown-check", target);
      if (sameRunTarget(target)) {
        running = true;
        poll();
      }
    } catch (error) {
      say("warn", "Could not start Markdown check", error.message);
    } finally {
      delete button.dataset.requesting;
      button.disabled = running;
    }
  }

  async function selectVerificationSession(target) {
    if (project?.root !== target.project) throw new Error("The open project has changed.");
    if (mode !== "code") setMode("code");
    if (sid !== target.session) await loadSession(target.session);
    if (!sameRunTarget(target)) throw new Error("The open Code session has changed.");
  }

  const returnToReply = document.createElement("button");
  returnToReply.type = "button";
  returnToReply.className = "rt-c__evidence-link rt-c__evidence-back";
  returnToReply.textContent = "← Back to reply";

  async function openVerification(target, origin) {
    await selectVerificationSession(target);
    if (!nodes.has(target.card)) await poll();
    const card = nodes.get(target.card);
    if (!card?.matches(".rt-c--verification") || !sameRunTarget(target)) throw new Error("The Verification card could not be found in this session.");
    if (origin && !origin.isConnected) return;
    const result = Number.isInteger(target.testIndex) ? card.querySelector(`[data-vfy-test-row="${target.testIndex}"]`) : card;
    if (!result) throw new Error("This test result is unavailable in the Verification card.");
    W.StrataSidebar?.hide();
    returnToReply.remove();
    if (origin) {
      (result.querySelector(".rt-vfy__result-main, .rt-vfy__head") || result).append(returnToReply);
      returnToReply.onclick = () => {
        returnToReply.remove();
        if (!origin.isConnected || !sameRunTarget(target)) return;
        origin.focus({preventScroll: true});
        origin.scrollIntoView({block: "center"});
      };
    }
    result.tabIndex = -1;
    result.focus({preventScroll: true});
    result.scrollIntoView({block: "center"});
  }

  async function rerunVerification(target) {
    await selectVerificationSession(target);
    await requestTestRerun({project: target.project, session: target.session, test: target.test});
  }

  async function sendTraced(path, body) {
    const visualiser = W.AlterModelVisualiser;
    const result = await api(path, {...body, visualise: !!visualiser,
      capture_payloads: visualiser?.capture("code") === true});
    try { visualiser?.track(result.trace_id, result.trace_key, body.session, "code"); }
    catch (error) { console.warn("Model Visualiser:", error); }
    return result;
  }

  async function resumeTask(button) {
    if (running || button.disabled || mode !== "code" || !project || !sid) return;
    const session = sid;
    button.disabled = true;
    try {
      await sendTraced("/agent/resume", {session, project: project.root, interruption: button.dataset.codeResume});
      if (session === sid && mode === "code") {
        running = true;
        failedRequest = false;
        poll();
      }
    } catch (e) {
      button.disabled = false;
      say("warn", "Could not resume the task", e.message);
    }
  }

  function addFileReference(root, path, line) {
    if (mode !== "code" || !project || project.root !== root) {
      say("warn", "Could not add file reference", "Open the search result’s project in Code mode.");
      return;
    }
    const at = Number.isSafeInteger(line) && line > 0 ? `, line ${line}` : "";
    const reference = `Project file ${JSON.stringify(path)}${at}.`;
    const draft = box.value;
    if (!draft.split("\n").includes(reference)) {
      const separator = draft && !draft.endsWith("\n") ? "\n" : "";
      box.setRangeText(separator + reference + "\n", draft.length, draft.length, "end");
      box.dispatchEvent(new Event("input", {bubbles: true}));
    }
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }

  async function send() {
    const draft = box.value, text = draft.trim();
    const att = typeof attachments !== "undefined" && Array.isArray(attachments) ? attachments : [];     // what is attached in the message box
    const images = att.filter((a) => a.kind !== "file" && typeof a.url === "string" && a.url.startsWith("data:image/")).map((a) => a.url);
    const files = att.filter((a) => a.kind === "file").map((a) => ({name: a.name, text: a.text}));
    if (!text && !images.length && !files.length) return;
    if (!project) return pick();
    if (!sid) {
      const root = project.root;
      await newSession();
      if (!sid || project?.root !== root || mode !== "code") return;
    }
    const session = sid;
    failedRequest = false;
    try {
      const r = await sendTraced("/agent/send", {session, message: text, images, files});
      if (r.queued) say("info", "Message queued", "Qwen reads it before its next step.");
      if (sid !== session || mode !== "code") return;
      if (box.value === draft) { box.value = ""; box.dispatchEvent(new Event("input", {bubbles: true})); }
      if (att.length) { try { attachments = []; if (typeof renderAttachments === "function") renderAttachments(); } catch (e) { /* the page's own list */ } }
      running = true; poll();
    } catch (e) { say("warn", "Could not send", e.message); }
  }
  form.addEventListener("submit", (e) => { if (mode === "code") { e.preventDefault(); e.stopImmediatePropagation(); send(); } }, true);
  box.addEventListener("keydown", (e) => {
    if (mode === "code" && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); e.stopImmediatePropagation(); send(); }
  }, true);
  view.addEventListener("click", (e) => {
    const handoff = e.target.closest("[data-code-design-handoff]");
    if (handoff) {
      const draft = designHandoffs.get(handoff.closest(".rt-c--tool"));
      if (draft && !running) {
        if (box.value.trim() || (typeof attachments !== "undefined" && attachments?.length)) {
          say("info", "Save your current draft first", "The design handoff opens a new Code session in the library.");
        } else pick({design: draft});
      }
      return;
    }
    const fileLink = e.target.closest("[data-code-file]");
    if (fileLink) {
      W.StrataFiles?.openReplyFile(fileLink.dataset.codeFile, Number(fileLink.dataset.codeLine), fileLink);
      return;
    }
    const testLink = e.target.closest("[data-code-verification]");
    if (testLink && project && sid) {
      const target = {project: project.root, session: sid, card: testLink.dataset.codeVerification,
        testIndex: Number(testLink.dataset.codeTestIndex)};
      openVerification(target, testLink).catch((err) => say("warn", "Could not open Verification", err.message));
      return;
    }
    if (e.target.closest(".rt-code__menuitem")) {
      view.querySelector(".rt-code__menu").hidden = true;
      view.querySelector("[data-code-menu]").setAttribute("aria-expanded", "false");
    }
    if (e.target.closest("[data-code-menu]")) { const menu = view.querySelector(".rt-code__menu"); menu.hidden = !menu.hidden;
      e.target.closest("[data-code-menu]").setAttribute("aria-expanded", String(!menu.hidden)); }
    else if (e.target.closest("[data-code-run]")) openRunDialog();
    else if (e.target.closest("[data-code-markdown]")) runMarkdownAction(e.target.closest("[data-code-markdown]"));
    else if (e.target.closest("[data-code-rerun]")) rerunTests(e.target.closest("[data-code-rerun]"));
    else if (e.target.closest("[data-code-pick]")) pick();
    else if (e.target.closest("[data-code-new]")) newSession();
    else if (e.target.closest("[data-code-stop]")) api("/agent/stop", {session: sid}).then(poll);
    else if (e.target.closest("[data-code-resume]")) resumeTask(e.target.closest("[data-code-resume]"));
    else if (e.target.closest("[data-code-restore]") && mode === "code") {
      const id = e.target.closest("[data-code-restore]").dataset.codeRestore;
      const text = nodes.get(id)?.querySelector(".rt-c__bubble")?.textContent;
      W.StrataRichLive?.restoreDraft?.(text);
    }
    else if (e.target.closest("[data-code-undo]")) doUndo(e.target.closest("[data-code-undo]").dataset.codeUndo);
    else if (e.target.closest("[data-code-undoall]")) { if (confirm("Undo every file change Qwen made in this session?")) doUndo(null); }
    else if (e.target.closest("[data-code-expand]")) { const pre = e.target.closest(".rt-c__detail").querySelector(".rt-c__res"); pre.classList.toggle("rt-c__res--all"); }
    else if (e.target.closest("[data-code-transcript]")) W.StrataTerminal?.download(e.target.closest("[data-code-transcript]").dataset.codeTranscript);
    else if (e.target.closest("[data-code-git]")) {
      if (W.StrataSidebar) { if (W.StrataSidebar.isOpen("changes")) W.StrataSidebar.hide(); else W.dispatchEvent(new Event("strata:git-open")); }
      else { gitEl.hidden = !gitEl.hidden; if (!gitEl.hidden) gitLoad(); }
    }
    else if (e.target.closest("[data-plan-go]")) planGo(e.target.closest("[data-plan-go]").dataset.planGo);
    else if (e.target.closest("[data-fe-toggle]")) {
      const el = e.target.closest(".rt-fe"), det = el.querySelector(".rt-fe__det"), open = det.hidden;
      det.hidden = !open; el.dataset.open = open ? "1" : "0";
      const b = e.target.closest("[data-fe-toggle]"); b.textContent = open ? "▾" : "▴"; b.setAttribute("aria-label", open ? "Hide details" : "Show details");
    }
    else if (e.target.closest("[data-fe-decide]")) {
      const b = e.target.closest("[data-fe-decide]");
      api("/agent/frontier/decide", {session: sid, fe: b.dataset.fe, issue: +b.dataset.issue, choice: b.dataset.feDecide}).then(poll).catch((err) => say("warn", "Could not do that", err.message));
    }
    else if (e.target.closest("[data-fe-sent]")) { if (W.StrataFrontier) W.StrataFrontier.openSent(e.target.closest("[data-fe-sent]").dataset.feSent); }
    else if (e.target.closest("[data-code-planfirst]")) {
      const b = e.target.closest("[data-code-planfirst]"), on = b.getAttribute("aria-pressed") !== "true";
      api("/agent/plan-next", {session: sid, on}).then((r) => { b.setAttribute("aria-pressed", String(r.plan_next));
        if (r.plan_next) say("info", "Plan first", "Your next message gets a frontier plan and acceptance tests before Qwen starts."); })
        .catch((err) => say("warn", "Could not change it", err.message));
    }
    else if (e.target.closest("[data-code-check]")) {
      api("/agent/frontier/check", {session: sid}).then(() => { running = true; poll(); }).catch((err) => say("warn", "Could not start the check", err.message));
    }
    else if (e.target.closest('[data-review="plan"]')) askReview("plan");
    else if (e.target.closest("[data-review-apply]")) {
      const t = e.target.closest(".rt-c--review").dataset.reviewText;
      box.value = "A reviewer (Claude) looked at your work and said:\n\n" + t + "\n\nAddress the points you agree with; say which ones you disagree with and why.";
      send();
    }
  });
  modeSel.addEventListener("change", async () => {
    if (!sid) return;
    try { await api("/agent/mode", {session: sid, mode: modeSel.value}); poll(); } catch (e) { say("warn", "Could not change the mode", e.message); }
  });

  // ------------------------------------------------------------------ undo
  async function doUndo(change, force) {
    try {
      const r = await api("/agent/undo", {session: sid, change, force: !!force});
      if (r.problems && r.problems.length) {
        if (confirm(r.problems.join("\n") + "\n\nUndo anyway? Changes made after Qwen's edit will be lost.")) return doUndo(change, true);
      }
      poll(); if (!gitEl.hidden) gitLoad();
    } catch (e) { say("warn", "Could not undo", e.message); }
  }

  // ------------------------------------------------------------------ plan mode: carry it out
  let planBar = null;
  function planOffer(show) {
    if (!show) { if (planBar) planBar.hidden = true; return; }
    if (!planBar) {
      planBar = document.createElement("div");
      planBar.className = "rt-planbar";
      planBar.innerHTML = `<span>Happy with the plan?</span>
        <button type="button" class="rt-code__btn" data-plan-go="ask">Carry it out, asking before each change</button>
        <button type="button" class="rt-code__btn rt-planbar__main" data-plan-go="accept">Carry it out, accepting edits</button>
        <button type="button" class="rt-code__btn" data-review="plan" title="Sends the plan to Claude with your Claude account (uses your plan)">Ask Claude to review the plan</button>`;
      log.after(planBar);
    }
    planBar.hidden = false;
  }
  async function planGo(m) {
    try {
      await api("/agent/mode", {session: sid, mode: m});
      await sendTraced("/agent/send", {session: sid, message: "The plan is approved. Carry it out now, then test it."});
      planOffer(false); running = true; poll();
    } catch (e) { say("warn", "Could not start", e.message); }
  }

  // ------------------------------------------------------------------ git panel
  const CODE = {"M": "modified", "A": "added", "D": "deleted", "R": "renamed", "?": "new", "U": "conflict"};
  let gitRoot = null, gitRequest = 0, gitSync = null;
  const gitSelected = new Set();
  const gitFetches = new Set();
  const reviewButton = gitEl.querySelector("[data-git-review]");
  const gitReviewHint = gitEl.querySelector("[data-git-review-hint]");
  W.addEventListener("strata:project-changed", () => {
    if (!W.StrataSidebar && !gitEl.hidden) gitLoad();
  });
  gitEl.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || project?.root !== gitRoot) return;
    const {gitFile, gitDiscard: discard, review, name, wtDiff: diff, wtMerge: merge, wtRemove: remove} = button.dataset;
    if (button.hasAttribute("data-git-refresh")) gitLoad();
    else if (button.hasAttribute("data-git-fetch")) fetchGit();
    else if (button.dataset.gitWorkflow) openGitWorkflow(button.dataset.gitWorkflow, button);
    else if (button.dataset.gitMergeAction) mergeAction(button);
    else if (button.hasAttribute("data-git-merge-test")) openRunDialog();
    else if (button.hasAttribute("data-git-review")) openGitReview(button);
    else if (button.hasAttribute("data-git-push-review")) openPushReview(button);
    else if (button.hasAttribute("data-git-branch")) gitBranch();
    else if (button.hasAttribute("data-git-test-commit")) testCommit(button);
    else if (button.dataset.codeTranscript) W.StrataTerminal?.download(button.dataset.codeTranscript);
    else if (gitFile) gitDiff(gitFile);
    else if (discard) gitDiscard(discard);
    else if (review) askReview(review, name);
    else if (diff) wtDiff(diff);
    else if (merge) wtMerge(merge);
    else if (remove) wtRemove(remove);
  });
  gitEl.addEventListener("change", (e) => {
    if (!e.target.matches("[data-git-select]") || project?.root !== gitRoot) return;
    const path = e.target.dataset.gitSelect;
    if (e.target.checked) gitSelected.add(path);
    else gitSelected.delete(path);
    gitReviewHint.hidden = gitSelected.size > 0;
  });
  function drawGitSync(sync) {
    gitSync = sync;
    const row = gitEl.querySelector(".rt-git__sync");
    row.hidden = !sync;
    if (!sync) return;
    const button = row.querySelector("[data-git-fetch]");
    const pending = gitFetches.has(gitRoot);
    button.hidden = !sync.target;
    button.disabled = pending;
    button.textContent = pending ? "Fetching…" : "Fetch";
    const messages = {detached: "Check out a branch to see sync status", unborn: "Make a first commit to see sync status",
      untracked: "No remote branch tracked", waiting: "Fetch to compare with the upstream", unavailable: "Branch comparison unavailable"};
    let message = messages[sync.state];
    if (sync.state === "tracked") {
      if (sync.ahead && sync.behind) message = `${sync.ahead} ahead · ${sync.behind} behind`;
      else if (sync.ahead) message = `${sync.ahead} ahead`;
      else if (sync.behind) message = `${sync.behind} behind`;
      else message = "Up to date";
    }
    row.querySelector("[data-git-sync-status]").textContent = [sync.upstream, message].filter(Boolean).join(" · ");
    row.querySelector("[data-git-sync-time]").textContent = sync.last_checked ?
      `Last fetched in Alter ${new Date(sync.last_checked * 1000).toLocaleString()}` :
      sync.target && sync.state === "tracked" ? "Based on local tracking data" : "";
  }
  async function fetchGit() {
    const root = project?.root, target = gitSync?.target;
    if (!root || root !== gitRoot || !target || gitFetches.has(root)) return;
    gitFetches.add(root);
    drawGitSync(gitSync);
    try {
      await api("/agent/git/fetch", {project: root, target});
    } catch (e) { say("warn", "Fetch failed", e.message); }
    finally {
      gitFetches.delete(root);
      if (project?.root === root) await gitLoad();
    }
  }
  async function gitLoad() {
    if (!project) return;
    const root = project.root, request = ++gitRequest;
    if (gitRoot !== root) {
      gitRoot = root;
      gitSelected.clear();
      reviewButton.disabled = true;
      gitReviewHint.hidden = true;
      gitEl.querySelector(".rt-git__files").innerHTML = "";
      gitEl.querySelector(".rt-git__diff").hidden = true;
      gitEl.querySelector(".rt-git__log").innerHTML = "";
      gitEl.querySelector(".rt-git__pushlog").innerHTML = "";
      drawGitSync(null);
      drawGitActions(null, null);
    }
    try {
      const d = await api(`/agent/git/status?project=${encodeURIComponent(root)}`);
      if (project?.root !== root || request !== gitRequest) return;
      const available = new Set(d.files.map((f) => f.path));
      for (const path of gitSelected) if (!available.has(path)) gitSelected.delete(path);
      gitEl.querySelector(".rt-git__branch").textContent = "⎇ " + (d.branch || "?");
      if (project.git && d.branch && project.git.branch !== d.branch) {
        project.git.branch = d.branch;
        W.dispatchEvent(new Event("strata:project-info"));
      }
      gitEl.querySelector(".rt-git__count").textContent = d.files.length ? `${d.files.length} changed` : "Clean";
      drawGitSync(d.sync);
      drawGitActions(d.sync, d.merge);
      gitEl.querySelector(".rt-git__files").innerHTML = d.files.map((f) => {
        const k = (f.code.trim()[0] || "?");
        return `<div class="rt-git__file"><input type="checkbox" data-git-select="${E(f.path)}" aria-label="Select ${E(f.path)}"${gitSelected.has(f.path) ? " checked" : ""}${d.merge ? " disabled" : ""}>
          <span class="rt-git__code rt-git__code--${E(k === "?" ? "new" : k)}">${E(CODE[k] || f.code)}</span>
          <button type="button" class="rt-git__path" data-git-file="${E(f.path)}">${E(f.path)}</button>
          ${k !== "?" && !d.merge ? `<button type="button" class="rt-git__discard" data-git-discard="${E(f.path)}" title="Throw away the changes to this file">Discard</button>` : ""}</div>`;
      }).join("") || `<div class="rt-git__none">Working tree clean.</div>`;
      drawCommitHistory(d.commits, d.test_recipe);
      drawPushHistory(d.pushes);
      reviewButton.disabled = !d.files.length || !!d.merge || reviewPending || commitPending;
      gitReviewHint.hidden = !d.files.length || !!d.merge || gitSelected.size > 0;
      const primary = !reviewButton.disabled ? reviewButton
        : d.merge ? null
        : d.sync?.behind ? gitEl.querySelector('[data-git-workflow="incoming"]')
        : d.sync?.ahead ? gitEl.querySelector("[data-git-push-review]")
        : d.sync?.target ? gitEl.querySelector("[data-git-fetch]") : null;
      primary?.setAttribute("data-git-primary", "");
      wtLoad();
    } catch (e) {
      if (project?.root !== root || request !== gitRequest) return;
      reviewButton.disabled = true;
      gitReviewHint.hidden = true;
      drawGitSync(null);
      drawGitActions(null, null);
      gitEl.querySelector(".rt-git__files").innerHTML = `<div class="rt-git__none">${E(e.message)}</div>`;
    }
  }
  let commitTestRequest = false;
  function drawCommitHistory(commits, recipe) {
    const log = gitEl.querySelector(".rt-git__log");
    log.innerHTML = commits?.length ? `<h3>Recent commits</h3>` + commits.map((commit) => {
      const test = commit.test;
      const pending = test?.status === "waiting" || test?.status === "running";
      const badge = test ? (pending ? (test.status === "waiting" ? "Awaiting approval" : "Testing commit") : checkBadge(test.status)) : "";
      const detail = test?.count ? `${test.count} ${test.count === 1 ? "test" : "tests"} · `
        + `Exit ${test.exit}` : Number.isInteger(test?.exit) ? `Exit ${test.exit}` : "";
      return `<div class="rt-git__commitrow">
        <div><code title="${E(commit.hash)}">${E(commit.short)}</code> ${E(commit.subject)}</div>
        ${badge ? `<div>${badge}${detail ? ` · ${E(detail)}` : ""}</div>` : ""}
        ${test?.detail ? `<div class="rt-vfy__detail">${E(test.detail)}</div>` : ""}
        <div class="rt-git__commitactions">
          ${recipe ? `<button type="button" class="rt-code__btn" data-git-test-commit="${E(commit.hash)}" data-test-recipe="${E(recipe.id)}"
            title="${E(recipe.command)}"${pending || running || commitTestRequest ? " disabled" : ""}>Test this commit</button>` : ""}
          ${test?.transcript ? `<button type="button" class="rt-c__expand" data-code-transcript="${E(test.transcript)}">Download test output</button>` : ""}
        </div></div>`;
    }).join("") + (recipe ? "" : `<div class="rt-vfy__detail">Run a project test to enable testing a commit.</div>`) : '<h3>Recent commits</h3><p class="rt-git__none">No commits yet.</p>';
  }
  function drawPushHistory(pushes) {
    const log = gitEl.querySelector(".rt-git__pushlog");
    const expanded = new Set(Array.from(log.querySelectorAll("details[open]"), (row) => row.dataset.pushId));
    const labels = {pushed: "Pushed", failed: "Rejected", up_to_date: "Already up to date", pushing: "Pushing…", unknown: "Outcome unknown"};
    log.innerHTML = `<h3>Recent pushes</h3>` + (pushes?.length ? pushes.map((push) => {
      const time = new Date(push.time * 1000);
      const status = labels[push.status] || labels.unknown;
      const count = push.commits.length;
      const description = push.status === "pushed" ? "" : " reviewed";
      return `<details class="rt-git__commitrow" data-push-id="${E(push.id)}"${expanded.has(push.id) ? " open" : ""}>
        <summary><b>${E(push.remote)}/${E(push.branch)}</b> · <span class="rt-git__pushstatus--${E(push.status)}">${E(status)}</span>
          <span class="rt-git__pushtime"><time datetime="${time.toISOString()}">${E(time.toLocaleString())}</time>
          · ${count}${description} ${count === 1 ? "commit" : "commits"}</span></summary>
        <ul>${push.commits.map((commit) => {
          const test = commit.test;
          const badge = test?.status === "waiting" || test?.status === "running" ? "Commit test pending" :
            test ? checkBadge(test.status) : "No recorded commit test";
          return `<li><code title="${E(commit.hash)}">${E(commit.short)}</code> ${E(commit.subject)}
            <div>${badge}${Number.isInteger(test?.count) ? ` · ${test.count} ${test.count === 1 ? "test" : "tests"}` : ""}</div></li>`;
        }).join("")}</ul></details>`;
    }).join("") : `<div class="rt-vfy__detail">Pushes made through Alter appear here.</div>`);
  }
  async function testCommit(button) {
    if (commitTestRequest || running || !project || !sid || button.disabled) return;
    const target = {project: project.root, session: sid, id: "test-commit",
      commit: button.dataset.gitTestCommit, test: button.dataset.testRecipe};
    if (mode !== "code") setMode("code");
    commitTestRequest = true;
    button.disabled = true;
    try {
      await api("/agent/project-commands", target);
      if (sameRunTarget(target)) {
        running = true;
        poll();
      }
    } catch (e) { say("warn", "Could not request commit test", e.message); }
    finally {
      commitTestRequest = false;
      if (project?.root === target.project) gitLoad();
    }
  }
  async function askReview(what, name) {
    if (!sid) return;
    if (!confirm("Send this to Claude for a review? It uses your Claude account and plan, and sends the " +
                 (what === "plan" ? "plan" : what === "commit" ? "last commit's changes" : "code changes") + " to Anthropic.")) return;
    try { await api("/agent/review", {session: sid, what, name}); running = running; poll(); say("info", "Asked Claude", "The review appears in the session when it is ready."); }
    catch (e) { say("warn", "Could not ask Claude", e.message); }
  }
  async function wtLoad() {
    const box = gitEl.querySelector(".rt-git__wts");
    try {
      const d = await api(`/agent/worktrees?project=${encodeURIComponent(project.root)}`);
      box.innerHTML = d.worktrees.length ? `<div class="rt-git__logtitle">Worker branches (worktrees)</div>` + d.worktrees.map((w) =>
        `<div class="rt-wt"><span class="rt-wt__name">⎇ ${E(w.branch)}</span><span class="rt-wt__info">${w.changed} changed file(s)${w.commits ? `, ${w.commits} commit(s)` : ""}</span>
          <button type="button" class="rt-code__btn" data-wt-diff="${E(w.name)}">Diff</button>
          <button type="button" class="rt-code__btn" data-review="worktree" data-name="${E(w.name)}">Review with Claude</button>
          <button type="button" class="rt-code__btn rt-wt__merge" data-wt-merge="${E(w.name)}">Merge</button>
          <button type="button" class="rt-git__discard" data-wt-remove="${E(w.name)}">Discard</button></div>`).join("") : "";
    } catch (e) { box.innerHTML = ""; }
  }
  async function wtDiff(name) {
    const pre = gitEl.querySelector(".rt-git__diff");
    try {
      const d = await api(`/agent/worktree/diff?project=${encodeURIComponent(project.root)}&name=${encodeURIComponent(name)}`);
      pre.innerHTML = String(d.diff).split("\n").map((l) => {
        const c = l.startsWith("+++") || l.startsWith("---") ? "h" : l.startsWith("@@") ? "at" : l[0] === "+" ? "add" : l[0] === "-" ? "del" : "ctx";
        return `<span class="rt-diff--${c}">${E(l) || " "}</span>`;
      }).join("\n");
      pre.hidden = false;
    } catch (e) { say("warn", "Could not show the diff", e.message); }
  }
  async function wtMerge(name) {
    if (!confirm(`Merge the worker branch into ${project.git ? project.git.branch : "your current branch"}? Its changes get committed and merged; the worktree is then removed.`)) return;
    try { await api("/agent/worktree/merge", {project: project.root, name}); say("success", "Merged", "The worker's changes are in your branch now."); gitLoad(); openProject(project.root, true); }
    catch (e) { say("warn", "Merge failed", e.message); }
  }
  async function wtRemove(name) {
    if (!confirm("Throw away this worker's branch and everything it changed? This cannot be undone.")) return;
    try { await api("/agent/worktree/remove", {project: project.root, name}); gitLoad(); }
    catch (e) { say("warn", "Could not discard", e.message); }
  }
  // other sessions working in the background: a dot in the list, a note when one finishes
  const wasRunningMap = new Map();
  async function bgPoll() {
    try {
      const d = await api("/agent/running");
      for (const x of d.sessions) {
        updateRailSession(x.id, x.title, x.running);
        if (wasRunningMap.get(x.id) && !x.running && x.id !== sid) say("success", "A background session finished", sessionDisplayTitle(x.title));
        wasRunningMap.set(x.id, x.running);
      }
    } catch (e) {}
    setTimeout(bgPoll, 3000);
  }
  setTimeout(bgPoll, 3000);
  function gitDiffHtml(diff) {
    return String(diff || "(no changes)").split("\n").map((l) => {
      const c = l.startsWith("+++") || l.startsWith("---") ? "h" : l.startsWith("@@") ? "at" : l[0] === "+" ? "add" : l[0] === "-" ? "del" : "ctx";
      return `<span class="rt-diff--${c}">${E(l) || " "}</span>`;
    }).join("\n");
  }
  async function gitDiff(path) {
    const pre = gitEl.querySelector(".rt-git__diff");
    const root = project.root;
    try {
      const d = await api(`/agent/git/diff?project=${encodeURIComponent(root)}&path=${encodeURIComponent(path)}`);
      if (project?.root !== root) return;
      pre.innerHTML = gitDiffHtml(d.diff);
      pre.hidden = false;
    } catch (e) { say("warn", "Could not show the diff", e.message); }
  }
  async function gitDiscard(path) {
    if (!confirm(`Throw away all uncommitted changes to ${path}? This cannot be undone.`)) return;
    try { await api("/agent/git/discard", {project: project.root, path}); gitEl.querySelector(".rt-git__diff").hidden = true; gitLoad(); }
    catch (e) { say("warn", "Could not discard", e.message); }
  }
  const gitReviewDialog = document.createElement("dialog");
  gitReviewDialog.className = "rt-pick rt-git-review";
  gitReviewDialog.setAttribute("aria-labelledby", "rt-git-review-title");
  gitReviewDialog.innerHTML = `<form class="rt-pick__inner">
    <div class="rt-pick__head"><b id="rt-git-review-title">Review and commit</b>
      <button type="button" class="rt-code__btn" data-review-close aria-label="Close">✕</button></div>
    <div data-review-branch></div>
    <ul class="rt-git-review__files" aria-label="Selected working files"></ul>
    <div class="rt-git-review__test" hidden></div>
    <div data-review-truncated hidden>Diff preview truncated</div>
    <pre class="rt-git__diff"></pre>
    <label>Commit message <input class="st-input" name="message" required></label>
    <div role="status" data-review-status></div>
    <div class="rt-git-review__actions">
      <button type="button" class="rt-code__btn" data-review-rerun hidden>Re-run tests</button>
      <button type="submit" class="st-btn st-btn--primary">Commit selected files</button>
    </div>
  </form>`;
  document.body.append(gitReviewDialog);
  let gitReview = null, reviewPending = false, commitPending = false;
  const gitReviewMessage = gitReviewDialog.querySelector("[name=message]");
  const gitReviewRerun = gitReviewDialog.querySelector("[data-review-rerun]");
  const gitReviewSubmit = gitReviewDialog.querySelector("[type=submit]");
  async function openGitReview(button) {
    if (reviewPending || commitPending || gitReviewDialog.open || project?.root !== gitRoot) return;
    if (!gitSelected.size) {
      gitReviewHint.hidden = false;
      gitEl.querySelector("[data-git-select]")?.focus();
      return;
    }
    const root = gitRoot, files = [...gitSelected], startMode = mode;
    reviewPending = true;
    button.disabled = true;
    try {
      const data = await api("/agent/git/commit-review", {project: root, files});
      if (project?.root !== root || mode !== startMode || files.length !== gitSelected.size || files.some((path) => !gitSelected.has(path))) return;
      if (gitReview?.project !== root) gitReviewMessage.value = "";
      gitReview = {...data, project: root};
      const {evidence, test} = data;
      const status = (path) => evidence?.during.includes(path) ? "Changed during the test" :
        evidence?.changed.includes(path) ? "Changed since tests passed" :
        evidence?.unavailable.includes(path) ? "Test comparison unavailable" :
        evidence?.paths.includes(path) ? "Matches tested working file" : "No recorded file comparison";
      gitReviewDialog.querySelector("[data-review-branch]").textContent = `Branch · ${data.branch}`;
      gitReviewDialog.querySelector(".rt-git-review__files").innerHTML = data.files.map((path) =>
        `<li><code>${E(path)}</code><span>${status(path)}</span></li>`).join("");
      const testLine = gitReviewDialog.querySelector(".rt-git-review__test");
      testLine.hidden = !evidence?.paths.length;
      testLine.textContent = test ? `Recorded test · ${test.title}` : "";
      gitReviewRerun.hidden = !(evidence?.changed.length || evidence?.during.length || evidence?.unavailable.length);
      gitReviewRerun.disabled = !test?.can_run;
      gitReviewDialog.querySelector("[data-review-truncated]").hidden = !data.truncated;
      gitReviewDialog.querySelector("pre").innerHTML = gitDiffHtml(data.diff);
      gitReviewDialog.querySelector("[data-review-status]").textContent = "";
      gitReviewSubmit.disabled = false;
      gitReviewDialog.showModal();
    } catch (e) { say("warn", "Could not review changes", e.message); }
    finally {
      reviewPending = false;
      button.disabled = !gitEl.querySelector("[data-git-select]");
    }
  }
  gitReviewDialog.querySelector("[data-review-close]").addEventListener("click", () => gitReviewDialog.close());
  gitReviewRerun.addEventListener("click", async () => {
    const target = gitReview;
    if (!target?.test || commitPending || target.project !== project?.root) return;
    gitReviewDialog.close();
    try { await rerunVerification({project: target.project, ...target.test}); }
    catch (e) { say("warn", "Could not request approval", e.message); }
  });
  gitReviewDialog.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const target = gitReview, message = gitReviewMessage.value.trim();
    if (!target || target.project !== project?.root || commitPending || gitReviewSubmit.disabled) return;
    if (!message) { gitReviewMessage.focus(); return; }
    commitPending = true;
    gitReviewSubmit.disabled = true;
    gitReviewRerun.disabled = true;
    try {
      const result = await api("/agent/git/commit", {project: target.project, files: target.files, review: target.review, message});
      if (gitReview === target) {
        gitReviewMessage.value = "";
        gitReviewDialog.close();
      }
      if (result.warning) say("warn", "Commit created", result.warning);
      else say("info", "Commit created", `${target.files.length} selected ${target.files.length === 1 ? "file" : "files"} committed.`);
      if (project?.root === target.project) { gitSelected.clear(); gitLoad(); }
    } catch (e) {
      gitReviewDialog.querySelector("[data-review-status]").textContent = e.message;
      gitLoad();
    } finally {
      commitPending = false;
      gitReviewSubmit.disabled = false;
      gitReviewRerun.disabled = !target.test?.can_run;
    }
  });
  const gitPushDialog = document.createElement("dialog");
  gitPushDialog.className = "rt-pick rt-git-review";
  gitPushDialog.setAttribute("aria-labelledby", "rt-git-push-title");
  gitPushDialog.innerHTML = `<div class="rt-pick__inner">
    <div class="rt-pick__head"><b id="rt-git-push-title">Review push</b>
      <button type="button" class="rt-code__btn" data-push-close aria-label="Close">✕</button></div>
    <div data-push-source class="rt-vfy__detail"></div>
    <label>Remote <select class="st-input" data-push-remote></select></label>
    <label>Destination branch <input class="st-input" data-push-branch spellcheck="false"></label>
    <div data-push-destination hidden></div>
    <ul class="rt-git-review__files" data-push-commits aria-label="Outgoing commits" hidden></ul>
    <div data-push-status role="status"></div>
    <div class="rt-git-review__actions">
      <button type="button" class="rt-code__btn" data-push-preview>Review commits</button>
      <button type="button" class="st-btn st-btn--primary" data-push-confirm hidden>Push</button>
    </div>
  </div>`;
  document.body.append(gitPushDialog);
  const pushRemote = gitPushDialog.querySelector("[data-push-remote]");
  const pushBranch = gitPushDialog.querySelector("[data-push-branch]");
  const pushStatus = gitPushDialog.querySelector("[data-push-status]");
  const pushDestination = gitPushDialog.querySelector("[data-push-destination]");
  const pushCommits = gitPushDialog.querySelector("[data-push-commits]");
  const pushConfirm = gitPushDialog.querySelector("[data-push-confirm]");
  const pushPreview = gitPushDialog.querySelector("[data-push-preview]");
  let pushProject = null, pushTargets = null, pushReview = null, pushPending = false, recentGitPush = null;

  function clearPushReview() {
    pushReview = null;
    pushStatus.textContent = "";
    pushDestination.hidden = true;
    pushCommits.hidden = true;
    pushConfirm.hidden = true;
  }

  async function openPushReview(button) {
    if (pushPending || gitPushDialog.open || project?.root !== gitRoot) return;
    const root = gitRoot;
    button.disabled = true;
    try {
      const data = await api(`/agent/git/push-targets?project=${encodeURIComponent(root)}`);
      if (project?.root !== root || gitPushDialog.open) return;
      pushProject = root;
      pushTargets = data;
      pushRemote.replaceChildren(...data.remotes.map((remote) => new Option(remote, remote)));
      pushRemote.value = data.remote;
      pushBranch.value = data.branch;
      gitPushDialog.querySelector("[data-push-source]").textContent = `Local branch · ${data.local_branch}`;
      clearPushReview();
      gitPushDialog.showModal();
    } catch (e) { say("warn", "Could not open push review", e.message); }
    finally { button.disabled = false; }
  }

  function setPushPending(pending) {
    pushPending = pending;
    for (const control of [pushRemote, pushBranch, pushPreview, pushConfirm]) control.disabled = pending;
  }

  pushRemote.addEventListener("change", () => {
    pushBranch.value = pushRemote.value === pushTargets.remote ? pushTargets.branch : pushTargets.local_branch;
    clearPushReview();
  });
  pushBranch.addEventListener("input", clearPushReview);
  gitPushDialog.querySelector("[data-push-close]").addEventListener("click", () => gitPushDialog.close());
  pushPreview.addEventListener("click", async () => {
    if (pushPending || !gitPushDialog.open || project?.root !== pushProject) return;
    const root = pushProject, remote = pushRemote.value, branch = pushBranch.value.trim();
    if (!branch) { pushBranch.focus(); return; }
    clearPushReview();
    setPushPending(true);
    pushStatus.textContent = "Checking the remote branch…";
    try {
      const data = await api("/agent/git/push-review", {project: root, remote, branch});
      if (project?.root !== root || !gitPushDialog.open) return;
      if (data.local_branch !== pushTargets.local_branch) throw new Error("The local branch changed. Reopen Review push.");
      pushReview = data;
      gitPushDialog.querySelector("[data-push-source]").textContent = `Local branch · ${data.local_branch} · ${data.head.slice(0, 10)}`;
      pushDestination.textContent = `${data.url} · ${data.branch}${data.tip ? "" : " · New remote branch"}`;
      pushDestination.hidden = false;
      pushCommits.innerHTML = data.commits.map((commit) => `<li><code title="${E(commit.hash)}">${E(commit.short)}</code>
        ${E(commit.subject)} ${commit.test ? (commit.test.status === "waiting" || commit.test.status === "running" ?
          "Commit test pending" : checkBadge(commit.test.status)) : '<span>No recorded commit test</span>'}</li>`).join("");
      pushCommits.hidden = !data.commits.length;
      pushConfirm.hidden = !data.commits.length;
      pushConfirm.textContent = `Push ${data.commits.length} ${data.commits.length === 1 ? "commit" : "commits"}`;
      pushStatus.textContent = data.commits.length ? "" : "This branch is up to date.";
    } catch (e) { pushStatus.textContent = e.message; }
    finally { setPushPending(false); }
  });
  pushConfirm.addEventListener("click", async () => {
    if (pushPending || pushConfirm.hidden || !gitPushDialog.open || !pushReview?.commits.length || project?.root !== pushProject) return;
    const root = pushProject, {remote, branch, tip, token} = pushReview;
    setPushPending(true);
    pushStatus.textContent = "Pushing the reviewed commits…";
    try {
      const result = await api("/agent/git/push", {project: root, review: {remote, branch, tip, token}});
      recentGitPush = {root, remote, branch, head: result.head};
      gitPushDialog.close();
      const title = result.status === "up_to_date" ? "Branch already up to date" : "Push complete";
      say("success", title, `${result.head.slice(0, 10)} · ${result.remote}/${result.branch}`);
      if (result.history_saved === false) say("warn", "Push history", "Alter could not save the push outcome.");
    } catch (e) {
      clearPushReview();
      pushStatus.textContent = e.message;
    } finally {
      setPushPending(false);
      if (project?.root === root) gitLoad();
    }
  });

  async function gitBranch() {
    const name = gitEl.querySelector(".rt-git__newbranch").value.trim();
    if (!name) return;
    try { await api("/agent/git/branch", {project: project.root, name}); gitEl.querySelector(".rt-git__newbranch").value = ""; gitLoad(); openProject(project.root, true); }
    catch (e) { say("warn", "Could not create the branch", e.message); }
  }

  let gitMerge = null, mergePending = false;
  function drawGitActions(sync, merge) {
    gitEl.querySelector("[data-git-primary]")?.removeAttribute("data-git-primary");
    gitMerge = merge;
    const upstream = gitEl.querySelector('[data-git-workflow="upstream"]');
    upstream.hidden = !sync || !(sync.target || sync.state === "untracked") || !!merge;
    upstream.textContent = sync?.target ? "Change upstream" : recentGitPush?.root === gitRoot ? "Track this branch" : "Set upstream";
    gitEl.querySelector('[data-git-workflow="incoming"]').hidden = !sync?.behind || !!merge;
    gitEl.querySelector('[data-git-workflow="pr"]').disabled = !!merge;
    gitEl.querySelector("[data-git-push-review]").disabled = !!merge;
    gitEl.querySelector("[data-git-branch]").disabled = !!merge;
    const panel = gitEl.querySelector(".rt-git__merge");
    panel.hidden = !merge;
    if (!merge) { panel.replaceChildren(); return; }
    const conflicts = Object.entries(merge.conflicts);
    const action = (kind, label, path = "") => `<button type="button" class="rt-code__btn" data-git-merge-action="${kind}"
      data-path="${E(path)}"${mergePending ? " disabled" : ""}>${label}</button>`;
    panel.innerHTML = `<b>Merge in progress</b>${conflicts.length ? `<p>Review each file. Choose a version, or edit the file and mark it resolved.</p>
      <div class="rt-git__merge-files">${conflicts.map(([path, stages]) => `<div>
        <button type="button" class="rt-git__path" data-git-file="${E(path)}" title="Show conflict diff">${E(path)}</button>
        <div class="rt-git-review__actions">${stages.includes(2) ? action("current", "Keep current", path) : ""}
          ${stages.includes(3) ? action("incoming", "Take incoming", path) : ""}${action("resolved", "Mark resolved", path)}</div></div>`).join("")}</div>` :
      `<pre>${E(merge.summary || "No staged file changes")}</pre>`}
      <div class="rt-git-review__actions">${!conflicts.length ? `<button type="button" class="rt-code__btn" data-git-merge-test>Run &amp; Test</button>
        ${action("finish", "Commit merge")}` : ""}${action("abort", "Abort merge")}</div>`;
  }

  async function mergeAction(button) {
    if (!gitMerge || mergePending || button.disabled) return;
    const root = gitRoot, {gitMergeAction: action, path} = button.dataset;
    const prompts = {current: `Replace the working version of ${path} with the current branch’s version?`,
      incoming: `Replace the working version of ${path} with the incoming branch’s version?`,
      finish: "Commit the staged merge shown in Changes?", abort: "Abort the merge and discard its conflict resolutions?"};
    if (prompts[action] && !confirm(prompts[action])) return;
    const {token, finish_token} = gitMerge;
    mergePending = true;
    drawGitActions(gitSync, gitMerge);
    try { await api("/agent/git/merge-action", {project: root, action, path, token, finish_token}); }
    catch (e) { say("warn", "Merge action could not finish", e.message); }
    finally {
      mergePending = false;
      if (project?.root === root) await gitLoad();
    }
  }

  const gitWorkflowDialog = document.createElement("dialog");
  gitWorkflowDialog.className = "rt-pick rt-git-review";
  gitWorkflowDialog.setAttribute("aria-labelledby", "rt-git-workflow-title");
  gitWorkflowDialog.innerHTML = `<form class="rt-pick__inner">
    <div class="rt-pick__head"><b id="rt-git-workflow-title"></b>
      <button type="button" class="rt-code__btn" data-workflow-close aria-label="Close">✕</button></div>
    <div data-workflow-branches>
      <label>Remote <select class="st-input" name="remote"></select></label>
      <label data-workflow-source>Remote branch <input class="st-input" name="branch" spellcheck="false"></label>
      <label data-workflow-base hidden>Base branch <input class="st-input" name="base" spellcheck="false"></label>
    </div>
    <div data-workflow-details></div>
    <div data-workflow-draft hidden>
      <label>Title <input class="st-input" name="title" maxlength="256"></label>
      <label>Description <textarea class="st-input" name="body" rows="10" maxlength="65000"></textarea></label>
    </div>
    <div data-workflow-status role="status"></div>
    <div class="rt-git-review__actions"><button type="submit" class="st-btn st-btn--primary"></button></div>
  </form>`;
  document.body.append(gitWorkflowDialog);
  const workflowForm = gitWorkflowDialog.querySelector("form");
  const workflowFields = workflowForm.elements;
  const workflowSubmit = workflowForm.querySelector('[type="submit"]');
  const workflowStatus = workflowForm.querySelector("[data-workflow-status]");
  const workflowDetails = workflowForm.querySelector("[data-workflow-details]");
  const workflowDraft = workflowForm.querySelector("[data-workflow-draft]");
  let workflow = null, workflowOpening = false;

  async function openGitWorkflow(kind, button) {
    if (workflowOpening || gitWorkflowDialog.open || !project) return;
    if (running) return say("info", "Finish the current Code request", "Open this Git review once the current request is idle.");
    workflowOpening = true;
    button.disabled = true;
    const root = gitRoot, startMode = mode;
    try {
      const incoming = kind === "incoming";
      const data = incoming ? await api("/agent/git/incoming-review", {project: root}) :
        await api(`/agent/git/push-targets?project=${encodeURIComponent(root)}`);
      if (project?.root !== root || mode !== startMode) return;
      workflow = {root, kind, data, draft: null, pending: false};
      workflowStatus.textContent = "";
      workflowDetails.replaceChildren();
      workflowDraft.hidden = true;
      workflowForm.querySelector("[data-workflow-branches]").hidden = incoming;
      workflowForm.querySelector("[data-workflow-base]").hidden = kind !== "pr";
      gitWorkflowDialog.querySelector("#rt-git-workflow-title").textContent =
        {upstream: "Set upstream", incoming: "Review incoming changes", pr: "Draft pull request"}[kind];
      workflowSubmit.hidden = false;
      workflowSubmit.disabled = false;
      if (incoming) {
        workflowDetails.innerHTML = `<b>${E(data.upstream)}</b>
          <ul class="rt-git-review__files">${data.commits.map((commit) => `<li><code title="${E(commit.hash)}">${E(commit.short)}</code> ${E(commit.subject)}</li>`).join("")}</ul>
          <pre>${E(data.summary)}</pre>${data.diff ? `<details><summary>Incoming diff</summary>
          <pre class="rt-git__diff">${gitDiffHtml(data.diff)}</pre></details>` : ""}
          ${data.truncated ? `<div class="rt-vfy__detail">Diff preview truncated</div>` : ""}`;
        workflowSubmit.textContent = data.mode === "fast_forward" ? "Fast-forward branch" : "Start merge";
        workflowSubmit.disabled = !data.clean || !data.commits.length;
        if (!data.clean) workflowStatus.textContent = "Commit or set aside your working changes first.";
        else if (!data.commits.length) workflowStatus.textContent = "There are no incoming commits to apply.";
        else if (data.mode === "merge") workflowStatus.textContent = "Review and test the merge before committing it.";
      } else {
        const pushed = recentGitPush?.root === root && recentGitPush.head === data.head ? recentGitPush : null;
        workflowFields.remote.replaceChildren(...data.remotes.map((remote) => new Option(remote, remote)));
        workflowFields.remote.value = pushed?.remote || data.remote;
        workflowFields.branch.value = pushed?.branch || data.branch;
        workflowFields.base.value = "main";
        workflowSubmit.textContent = kind === "pr" ? "Review draft" : "Set upstream";
        if (kind === "pr") workflowStatus.textContent = "Use a published branch on GitHub.com. Creating the draft requires a signed-in GitHub CLI.";
      }
      gitWorkflowDialog.showModal();
    } catch (e) { say("warn", "Could not open review", e.message); }
    finally { button.disabled = false; workflowOpening = false; }
  }

  workflowForm.querySelector("[data-workflow-close]").addEventListener("click", () => gitWorkflowDialog.close());
  workflowForm.querySelector("[data-workflow-branches]").addEventListener("input", () => {
    if (workflow?.kind !== "pr") return;
    workflow.draft = null;
    workflowDraft.hidden = true;
    workflowDetails.replaceChildren();
    workflowStatus.textContent = "";
    workflowSubmit.textContent = "Review draft";
  });
  workflowForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const active = workflow;
    if (!gitWorkflowDialog.open || !active || active.pending || active.root !== project?.root || workflowSubmit.disabled) return;
    if (running) { workflowStatus.textContent = "Finish the current Code request first."; return; }
    const {root, data, kind, draft} = active;
    const {remote, branch, base, title, body} = workflowFields;
    const params = {project: root, remote: remote.value, head: branch.value.trim(), base: base.value.trim()};
    const endpoint = kind === "upstream" ? "upstream" : kind === "incoming" ? "incoming-apply" : draft ? "pr-create" : "pr-review";
    const payload = {upstream: {project: root, local_branch: data.local_branch, remote: remote.value, branch: params.head},
      "incoming-apply": {project: root, token: data.token}, "pr-review": params,
      "pr-create": {...params, token: draft?.token, title: title.value, body: body.value}}[endpoint];
    active.pending = true;
    for (const input of [remote, branch, base, title, body, workflowSubmit]) input.disabled = true;
    workflowStatus.textContent = "Working…";
    try {
      const result = await api(`/agent/git/${endpoint}`, payload);
      if (workflow !== active || !gitWorkflowDialog.open || project?.root !== root) return;
      if (endpoint === "pr-review") {
        active.draft = result;
        title.value = result.title;
        body.value = result.body;
        workflowDraft.hidden = false;
        workflowDetails.textContent = `${result.repository} · ${result.head} into ${result.base} · ${result.tip.slice(0, 10)}`;
        workflowStatus.textContent = "Review the title and description before creating the draft on GitHub.";
        workflowSubmit.textContent = "Create draft on GitHub";
      } else if (endpoint === "pr-create") {
        const link = document.createElement("a");
        link.href = result.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Open draft pull request on GitHub";
        workflowStatus.replaceChildren(link);
        workflowSubmit.hidden = true;
        workflowDraft.hidden = true;
        workflowForm.querySelector("[data-workflow-branches]").hidden = true;
      } else {
        gitWorkflowDialog.close();
        say("success", kind === "upstream" ? "Upstream set" : result.state === "merging" ? "Merge started" : "Branch updated");
      }
    } catch (e) {
      if (workflow === active) workflowStatus.textContent = e.message;
    } finally {
      active.pending = false;
      if (workflow === active) for (const input of [remote, branch, base, title, body, workflowSubmit]) input.disabled = false;
      if (project?.root === root && (kind === "incoming" || kind === "upstream")) gitLoad();
    }
  });

  // ------------------------------------------------------------------ project commands
  const runDialog = document.createElement("dialog");
  runDialog.className = "rt-pick rt-work-dialog rt-code-run";
  runDialog.setAttribute("aria-labelledby", "rt-code-run-title");
  runDialog.innerHTML = `
    <form class="rt-work-dialog__layout">
      <header class="rt-work-dialog__head">
        <div><h2 id="rt-code-run-title">Run &amp; Test</h2><div class="rt-code-run__cwd"></div></div>
        <button type="button" class="rt-work-dialog__close" data-run-close aria-label="Close">✕</button>
      </header>
      <div class="rt-work-dialog__body">
        <div class="rt-run__filters">
          <label>Commands<select class="st-input" data-run-group></select></label>
          <label data-run-filter-label>Find a command<input class="st-input" type="search" data-run-filter placeholder="Search by name or command"></label>
        </div>
        <div data-run-choices role="radiogroup" aria-label="Project commands"></div>
        <div data-run-manual hidden>
          <label>Command<input class="st-input" data-run-text maxlength="8000" spellcheck="false"></label>
          <label class="rt-run__check"><input type="checkbox" data-run-background> Run in the background</label>
        </div>
        <details class="rt-run__location"><summary>Working folder</summary><p data-run-path></p></details>
        <details data-run-requirements hidden>
          <summary>Project requirements <span data-run-count></span></summary>
          <ul data-run-tools></ul>
        </details>
      </div>
      <footer class="rt-work-dialog__foot rt-run__footer">
        <div data-run-preview hidden><pre aria-label="Command preview"></pre><small></small></div>
        <p class="muted small" data-run-plan hidden>Switch out of Plan only mode to request approval.</p>
        <button type="submit" class="st-btn st-btn--primary">Request approval</button>
      </footer>
    </form>`;
  document.body.append(runDialog);
  const runGroup = runDialog.querySelector("[data-run-group]");
  const runFilter = runDialog.querySelector("[data-run-filter]");
  const runChoices = runDialog.querySelector("[data-run-choices]");
  const runText = runDialog.querySelector("[data-run-text]");
  const runBackground = runDialog.querySelector("[data-run-background]");
  const runRequirements = runDialog.querySelector("[data-run-requirements]");
  const runSubmit = runDialog.querySelector('[type="submit"]');
  let runTarget = null, runGroups = new Map(), runSelected = null;

  function sameRunTarget(target) {
    return target && mode === "code" && project?.root === target.project && sid === target.session;
  }
  function syncRunPreview() {
    const manual = runGroup.value === "";
    const preview = runDialog.querySelector("[data-run-preview]");
    preview.hidden = !runSelected || manual;
    preview.querySelector("pre").textContent = runSelected?.command || "";
    preview.querySelector("small").textContent = [
      runSelected?.background ? "Background job" : "Foreground command",
      runSelected?.source && `From ${runSelected.source}`
    ].filter(Boolean).join(" · ");
    runSubmit.disabled = pmode === "plan" || (manual ? !runText.value.trim() : !runSelected);
  }
  function renderRunChoices() {
    const manual = runGroup.value === "";
    runDialog.querySelector("[data-run-manual]").hidden = !manual;
    runDialog.querySelector("[data-run-filter-label]").hidden = manual;
    runChoices.hidden = manual;
    const query = runFilter.value.trim().toLowerCase();
    const shown = (runGroups.get(runGroup.value) || []).filter((item) =>
      item.label.toLowerCase().includes(query) || item.command.toLowerCase().includes(query));
    if (!shown.includes(runSelected)) runSelected = shown[0] || null;
    runChoices.innerHTML = shown.map((item, index) => `<label class="rt-run__command">
      <input type="radio" name="run-command" value="${index}" ${item === runSelected ? "checked" : ""}>
      <span>${E(item.label)}</span>
    </label>`).join("") || '<p class="muted small">No commands match your search.</p>';
    runChoices.onchange = (event) => {
      if (event.target.name === "run-command") {
        runSelected = shown[Number(event.target.value)] || null;
        syncRunPreview();
      }
    };
    syncRunPreview();
  }
  function showRunRequirements(items) {
    runRequirements.hidden = !items.length;
    runRequirements.open = false;
    const missing = items.filter((item) => !item.on_path).length;
    const issues = items.filter((item) => item.issues.length).length;
    runRequirements.querySelector("[data-run-count]").textContent = [
      `${items.length} detected`, missing && `${missing} missing from PATH`, issues && `${issues} with config issues`
    ].filter(Boolean).join(" · ");
    runRequirements.querySelector("[data-run-tools]").innerHTML = items.map((item) => `<li>
      <div class="rt-run__tool"><b>${E(item.label)}</b><span>${item.on_path ? "Found on PATH" : "Missing from PATH"}</span></div>
      <small>${E(item.files.join(", "))}</small>
      <small>${E(item.note)}</small>
      ${[...item.details, ...item.issues].map((line) => `<small>${E(line)}</small>`).join("")}
    </li>`).join("");
  }
  async function openRunDialog() {
    if (!project || !sid) return pick();
    if (running) return say("info", "Run & Test", "Finish the current request before starting a project command.");
    const target = {project: project.root, session: sid};
    try {
      const data = await api("/agent/project-commands?" + new URLSearchParams(target));
      if (!sameRunTarget(target) || runDialog.open) return;
      runTarget = target;
      const cwd = runDialog.querySelector(".rt-code-run__cwd");
      cwd.textContent = project.name;
      cwd.title = data.cwd;
      runDialog.querySelector("[data-run-path]").textContent = data.cwd;
      showRunRequirements(data.requirements || []);
      runGroups = new Map();
      for (const item of data.commands) {
        const label = item.group || "Project scripts";
        if (!runGroups.has(label)) runGroups.set(label, []);
        runGroups.get(label).push(item);
      }
      runGroup.replaceChildren(...[...runGroups.keys()].map((name) => new Option(name, name)),
        new Option("Custom command", ""));
      runDialog.querySelector("[data-run-plan]").hidden = pmode !== "plan";
      runSelected = null;
      runFilter.value = runText.value = "";
      runBackground.checked = false;
      renderRunChoices();
      runDialog.showModal();
      runGroup.focus();
    } catch (e) { say("warn", "Could not open Run & Test", e.message); }
  }
  runGroup.addEventListener("change", () => {
    runFilter.value = "";
    renderRunChoices();
    if (runGroup.value === "") runText.focus();
  });
  runFilter.addEventListener("input", renderRunChoices);
  runFilter.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
  runText.addEventListener("input", syncRunPreview);
  runDialog.querySelector("[data-run-close]").addEventListener("click", () => runDialog.close());
  runDialog.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const target = runTarget;
    if (!sameRunTarget(target)) { runDialog.close(); return; }
    if (pmode === "plan" || running || runSubmit.disabled) return;
    const id = runSelected?.id || "manual";
    const command = runSelected?.command || runText.value.trim();
    if (!command) return;
    runSubmit.disabled = true;
    try {
      await api("/agent/project-commands", {...target, id, command, background: runBackground.checked});
      runDialog.close();
      if (sameRunTarget(target)) { running = true; poll(); }
    } catch (err) { say("warn", "Could not request approval", err.message); }
    finally { if (runDialog.open) syncRunPreview(); }
  });

  // ------------------------------------------------------------------ the project picker
  const dlg = document.createElement("dialog");
  dlg.className = "rt-pick rt-work-dialog rt-project-picker";
  dlg.setAttribute("aria-labelledby", "rt-project-picker-title");
  dlg.innerHTML = `<div class="rt-work-dialog__layout">
    <header class="rt-work-dialog__head">
      <h2 id="rt-project-picker-title">Choose a project</h2>
      <button type="button" class="rt-work-dialog__close" data-p-close aria-label="Close">✕</button>
    </header>
    <nav class="rt-project-picker__sources" aria-label="Project sources">
      <button type="button" data-p-source="browse">Browse folders</button>
      <button type="button" data-p-source="recent">Recent projects</button>
      <button type="button" data-p-source="clone">Clone repository</button>
    </nav>
    <div class="rt-work-dialog__body">
      <p data-p-error class="rt-project-picker__error" role="alert" hidden></p>
      <section data-p-view="browse">
        <div class="rt-project-picker__location">
          <button class="st-btn st-btn--secondary" type="button" data-p-up aria-label="Parent folder">↑</button>
          <nav data-p-crumbs class="rt-project-picker__crumbs" aria-label="Folder location"></nav>
        </div>
        <div class="rt-project-picker__shortcuts">
          <button type="button" class="st-btn st-btn--secondary" data-p-home>Home</button>
          <button type="button" class="st-btn st-btn--secondary" data-p-projects>Projects</button>
          <label data-p-drives-label hidden>Drive <select class="st-input" data-p-drives aria-label="Drive"></select></label>
        </div>
        <details data-p-path-section>
          <summary>Go to a path</summary>
          <div class="rt-pick__row">
            <input class="st-input rt-pick__path" aria-label="Folder path" placeholder="F:\\code\\my-app" spellcheck="false">
            <button type="button" class="st-btn st-btn--secondary" data-p-go>Go</button>
          </div>
        </details>
        <div class="rt-project-picker__filter">
          <input type="search" class="st-input" data-p-filter aria-label="Filter folders" placeholder="Filter folders">
          <label><input type="checkbox" data-p-hidden> Show hidden and cache folders</label>
        </div>
        <p data-p-list-status class="muted small" role="status" tabindex="-1"></p>
        <div data-p-list class="rt-project-picker__list"></div>
      </section>
      <section data-p-view="recent" hidden>
        <input type="search" class="st-input" data-p-recent-filter aria-label="Search recent projects" placeholder="Search recent projects">
        <div data-p-recent-list class="rt-project-picker__list"></div>
      </section>
      <section data-p-view="clone" hidden>
        <label>Git repository URL
          <input class="st-input rt-pick__url" placeholder="https://github.com/owner/repo" spellcheck="false">
        </label>
        <p class="muted small">Alter puts clones in your Projects folder.</p>
      </section>
    </div>
    <footer class="rt-work-dialog__foot">
      <span data-p-current class="rt-project-picker__current"></span>
      <button type="button" class="st-btn st-btn--primary" data-p-open>Open this folder</button>
      <button type="button" class="st-btn st-btn--primary" data-p-clone hidden>Clone and open</button>
    </footer>
  </div>`;
  document.body.append(dlg);
  const pathIn = dlg.querySelector(".rt-pick__path"), urlIn = dlg.querySelector(".rt-pick__url");
  const folderFilter = dlg.querySelector("[data-p-filter]"), recentFilter = dlg.querySelector("[data-p-recent-filter]");
  const folderList = dlg.querySelector("[data-p-list]"), folderStatus = dlg.querySelector("[data-p-list-status]");
  const pickerError = dlg.querySelector("[data-p-error]");
  const pickerOpen = dlg.querySelector("[data-p-open]"), pickerClone = dlg.querySelector("[data-p-clone]");
  const pickerCurrent = dlg.querySelector("[data-p-current]");
  const pickerDrives = dlg.querySelector("[data-p-drives]");
  let browseAt = null, pickerRecent = [], projectsDir = "", selectedRecent = "";
  let pickerSource = "browse", browseId = 0, browseTimer = 0, browsing = false, pickerBusy = false;

  function showPickerError(text = "") {
    pickerError.textContent = text;
    pickerError.hidden = !text;
  }

  function syncPickerFooter() {
    const root = pickerSource === "recent" ? selectedRecent : browseAt?.path;
    const label = root?.split(/[\\/]/).filter(Boolean).pop() || root || "";
    pickerCurrent.textContent = pickerSource === "clone" ? "" : label;
    pickerCurrent.title = pickerSource === "clone" ? "" : root || "";
    pickerOpen.hidden = pickerSource === "clone";
    pickerOpen.textContent = pickerSource === "recent" ? "Open project" : "Open this folder";
    pickerOpen.disabled = pickerBusy || !root || (pickerSource === "browse" && (browsing || !browseAt.parent));
    pickerClone.hidden = pickerSource !== "clone";
    pickerClone.disabled = pickerBusy || !urlIn.value.trim();
  }

  function pickerRow(value, name, path = "") {
    const active = selectedRecent === value && !!path;
    return `<button type="button" class="rt-project-picker__row" ${path ? "data-p-recent" : "data-p-dir"}="${E(value)}"${path ? ` aria-pressed="${active}"` : ""}>
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 6h7l2 3h9v10H3z"/></svg>
      <span><strong>${E(name)}</strong>${path ? `<small>${E(path)}</small>` : ""}</span>
      ${path ? "" : '<span aria-hidden="true">›</span>'}
    </button>`;
  }

  function renderRecent() {
    const query = recentFilter.value.trim().toLowerCase();
    const matches = pickerRecent.filter((item) => item.name.toLowerCase().includes(query) || item.root.toLowerCase().includes(query));
    if (!matches.some((item) => item.root === selectedRecent)) selectedRecent = "";
    dlg.querySelector("[data-p-recent-list]").innerHTML = matches.map((item) =>
      pickerRow(item.root, projectDisplayName(item.name), item.root)).join("") ||
      `<p class="muted small">${query ? "No matching projects." : "No recent projects yet."}</p>`;
    syncPickerFooter();
  }

  function setPickerSource(source) {
    if (pickerBusy) return;
    pickerSource = source;
    showPickerError();
    for (const button of dlg.querySelectorAll("[data-p-source]")) button.setAttribute("aria-pressed", String(button.dataset.pSource === source));
    for (const section of dlg.querySelectorAll("[data-p-view]")) section.hidden = section.dataset.pView !== source;
    if (source === "recent") renderRecent();
    syncPickerFooter();
  }

  async function browse(path, filter = false) {
    clearTimeout(browseTimer);
    const id = ++browseId;
    if (!filter) folderFilter.value = "";
    const query = folderFilter.value.trim();
    const focusBefore = document.activeElement;
    browsing = true;
    showPickerError();
    folderList.setAttribute("aria-busy", "true");
    folderStatus.textContent = "Loading folders…";
    syncPickerFooter();
    try {
      const params = new URLSearchParams({path: path || "", q: query,
        hide_clutter: dlg.querySelector("[data-p-hidden]").checked ? "0" : "1"});
      const data = await api("/agent/browse?" + params);
      if (id !== browseId || !dlg.open) return;
      browseAt = data;
      pathIn.value = data.path;
      dlg.querySelector("[data-p-up]").disabled = !data.parent;
      dlg.querySelector("[data-p-crumbs]").innerHTML = (data.crumbs || [{label: data.path, path: data.path}]).map((crumb, i, all) =>
        i + 1 === all.length ? `<span aria-current="location" title="${E(crumb.path)}">${E(crumb.label)}</span>`
          : `<button type="button" data-p-dir="${E(crumb.path)}" title="${E(crumb.path)}">${E(crumb.label)}</button><span aria-hidden="true">›</span>`).join("");
      const drives = data.drives || [];
      dlg.querySelector("[data-p-drives-label]").hidden = !drives.length;
      pickerDrives.replaceChildren(new Option("Choose drive", ""), ...drives.map((drive) => new Option(drive, drive)));
      pickerDrives.value = drives.find((drive) => data.path.toLowerCase().startsWith(drive.toLowerCase())) || "";
      const prefix = data.path.replace(/[\\/]+$/, "") + "/";
      folderList.innerHTML = data.dirs.map((name) => pickerRow(prefix + name, name)).join("");
      folderStatus.textContent = data.truncated ? "Showing 300 folders. Filter to narrow the list."
        : data.dirs.length ? `${data.dirs.length} ${data.dirs.length === 1 ? "folder" : "folders"}`
          : query ? "No folders match your search." : "No folders here.";
      if (!filter && focusBefore?.matches("[data-p-dir]") && !focusBefore.isConnected) folderStatus.focus({preventScroll: true});
    } catch (error) {
      if (id !== browseId || !dlg.open) return;
      folderStatus.textContent = "Could not load that folder.";
      showPickerError(error.message);
    } finally {
      if (id === browseId) {
        browsing = false;
        folderList.removeAttribute("aria-busy");
        syncPickerFooter();
      }
    }
  }

  let pickerDesign = null;
  async function pick({design = null} = {}) {
    if (dlg.open) return;
    pickerDesign = design;
    if (design) recentFilter.value = "";
    dlg.querySelector("#rt-project-picker-title").textContent = design ? "Choose the design library" : "Choose a project";
    setPickerSource(design ? "recent" : "browse");
    dlg.showModal();
    try {
      const data = await api("/agent/projects");
      if (!dlg.open) return;
      pickerRecent = data.recent;
      projectsDir = data.projects_dir;
      selectedRecent = "";
      if (pickerSource === "recent") renderRecent();
      else browse(project?.root || "");
    } catch (error) {
      showPickerError(error.message);
    }
  }

  async function finishPicker(path, cloneUrl = "") {
    if (pickerBusy) return;
    pickerBusy = true;
    showPickerError();
    syncPickerFooter();
    if (cloneUrl) pickerClone.textContent = "Cloning…";
    const design = pickerDesign;
    try {
      if (cloneUrl) path = (await api("/agent/clone", {url: cloneUrl})).root;
      if (await openProject(path, false, showPickerError, Boolean(design))) {
        dlg.close();
        if (design) {
          const brief = "Review and incorporate this design pattern in the current design-language repository. Read SKILL.md and the relevant variant or pattern first. "
            + "Keep unrelated files and existing approved rules unchanged. Check that any examples are safe for a public repo. "
            + "Show the result for review in Changes. Do not commit or push.\n\n"
            + `## ${design.title}\n\n${design.pattern}`;
          if (W.StrataRichLive) W.StrataRichLive.restoreDraft(brief);
          else {
            box.value = brief;
            box.dispatchEvent(new Event("input", {bubbles: true}));
            box.focus();
          }
        }
      }
    } catch (error) {
      showPickerError(error.message);
    } finally {
      pickerBusy = false;
      pickerClone.textContent = "Clone and open";
      syncPickerFooter();
    }
  }

  dlg.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || pickerBusy) return;
    if (button.hasAttribute("data-p-close")) dlg.close();
    else if (button.dataset.pSource) setPickerSource(button.dataset.pSource);
    else if (button.dataset.pRecent) {
      selectedRecent = button.dataset.pRecent;
      for (const item of dlg.querySelectorAll("[data-p-recent]")) item.setAttribute("aria-pressed", String(item === button));
      syncPickerFooter();
    } else if (button.dataset.pDir) browse(button.dataset.pDir);
    else if (button.hasAttribute("data-p-up") && browseAt?.parent) browse(browseAt.parent);
    else if (button.hasAttribute("data-p-home")) browse("");
    else if (button.hasAttribute("data-p-projects")) browse(projectsDir);
    else if (button.hasAttribute("data-p-go") && pathIn.value.trim()) browse(pathIn.value.trim());
    else if (button === pickerOpen) finishPicker(pickerSource === "recent" ? selectedRecent : browseAt.path);
    else if (button === pickerClone) finishPicker("", urlIn.value.trim());
  });
  pickerDrives.addEventListener("change", () => { if (pickerDrives.value) browse(pickerDrives.value); });
  pathIn.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && pathIn.value.trim()) { event.preventDefault(); browse(pathIn.value.trim()); }
  });
  urlIn.addEventListener("input", syncPickerFooter);
  urlIn.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !pickerClone.disabled) { event.preventDefault(); finishPicker("", urlIn.value.trim()); }
  });
  folderFilter.addEventListener("input", () => {
    clearTimeout(browseTimer);
    if (browseAt) browseTimer = setTimeout(() => browse(browseAt.path, true), 180);
  });
  dlg.querySelector("[data-p-hidden]").addEventListener("change", () => { if (browseAt) browse(browseAt.path, true); });
  recentFilter.addEventListener("input", renderRecent);
  dlg.addEventListener("cancel", (event) => { if (pickerBusy) event.preventDefault(); });
  dlg.addEventListener("close", () => { ++browseId; clearTimeout(browseTimer); browsing = false; pickerDesign = null; });

  // The desktop review bar leaves extra space after the last Code step.
  const approveBar = document.querySelector(".rt-approve");
  if (approveBar) new ResizeObserver(() => {
    const extra = approveBar.hidden || approveBar.closest("dialog") ? 0 : approveBar.offsetHeight;
    view.style.setProperty("--rt-code-approval-space", `${extra}px`);
  }).observe(approveBar);

  W.StrataCode = {activeSession: () => (mode === "code" ? sid : null), mode: () => mode,
    project: () => project, pickProject: pick, closeProject, projectDisplayName, addFileReference, openVerification, rerunVerification,
    gitLoad: () => gitLoad(), running: () => running, requestFailed: () => !running && failedRequest,
    used: () => (mode === "code" && sid ? used : null),
    budget: () => (mode === "code" && sid ? contextBudget : null),
    state: () => (mode === "code" && sid ? {session: sid, mode: pmode, todos: lastTodos, changes, running, plan: lastPlan} : null),
    async openSession(root, id) {                     // from the sidebar's Tasks panel
      if (mode !== "code") setMode("code");
      if (!project || project.root.toLowerCase() !== String(root).toLowerCase()) { ls.set("session", id); sid = id; await openProject(root, true); }
      else loadSession(id);
    }};
  setMode(mode);
  poll();
})(window);
