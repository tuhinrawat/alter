// richtext-sidebar.js - the left navigation and one tool panel at a time beside the conversation.
// Panels: Tasks (sessions, helpers, background jobs, GPU queue), Terminal, Changes (git),
// Plan (task list, mode, file changes), System (GPU, memory, context). Other scripts add panels with StrataSidebar.register.
// Approvals never live here: they stay above the message box so they cannot be missed.
"use strict";
(function (W) {
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const main = document.querySelector("main");
  if (!main) return;
  const ls = {get: (k, d) => { try { const v = localStorage.getItem("strata.sidebar." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
              set: (k, v) => { try { localStorage.setItem("strata.sidebar." + k, JSON.stringify(v)); } catch (e) {} }};
  const mode = () => (W.StrataCode ? W.StrataCode.mode() : "chat");

  const side = document.createElement("aside");
  side.className = "rt-sb"; side.hidden = true; side.setAttribute("aria-label", "Side panel");
  side.innerHTML = `<div class="rt-sb__grip" title="Drag to resize" role="separator" aria-label="Resize the right panel" aria-orientation="vertical" tabindex="0"></div>
    <div class="rt-sb__head"><span class="rt-sb__title"></span><span class="rt-sb__sub"></span>
      <button type="button" class="rt-sb__x" aria-label="Close the side panel">✕</button></div>
    <div class="rt-sb__body"></div>`;
  const strip = document.createElement("nav");
  strip.className = "rt-sbstrip"; strip.setAttribute("aria-label", "Alter tools");
  const sidebar = document.getElementById("sidebar");
  const projectStrip = sidebar ? document.createElement("nav") : strip;
  if (sidebar) {
    projectStrip.className = "rt-sbstrip rt-sbstrip--project";
    projectStrip.setAttribute("aria-label", "Project tools");
    sidebar.append(projectStrip);
  }
  if (sidebar) sidebar.classList.add("rt-dock");
  const sidebarToggle = document.getElementById("sidebar-toggle");
  if (sidebar && sidebarToggle) {
    const labelToggle = () => {
      const label = sidebar.dataset.open === "false" ? "Expand sidebar" : "Collapse sidebar";
      sidebarToggle.title = label;
      sidebarToggle.setAttribute("aria-label", label);
    };
    new MutationObserver(labelToggle).observe(sidebar, {attributes: true, attributeFilter: ["data-open"]});
    labelToggle();
  }
  main.append(side);
  (sidebar || main).append(strip);
  const body = side.querySelector(".rt-sb__body");
  const panels = new Map();       // id -> {id, icon, title, el, show, hide, button}
  let current = null;

  const toolIcons = {
    session: "M8 7l-5 5 5 5m8-10 5 5-5 5m-2-14-4 18",
    files: "M3 6h7l2 3h9v10H3z",
    changes: "M8 5a2 2 0 1 0-4 0 2 2 0 0 0 4 0Zm0 14a2 2 0 1 0-4 0 2 2 0 0 0 4 0Zm12-13a2 2 0 1 0-4 0 2 2 0 0 0 4 0ZM6 7v10m0-3c8 0 12-2 12-6",
    tasks: "M4 5h16v15H4zm5 0V3h6v2m-7 8 2 2 5-5",
    terminal: "M3 4h18v16H3zm4 4 4 4-4 4m6 0h4",
    preview: "M3 5h18v14H3zm0 4h18m-10 2 4 2-4 2z",
    lessons: "M12 6c-4-3-7-3-9-2v15c3-1 6-1 9 2 3-3 6-3 9-2V4c-2-1-5-1-9 2Zm0 0v15",
    modelvisualiser: "M3 12h4l3-7 4 14 3-7h4",
    analytics: "M3 4v16h18M7 15v-4m5 4V7m5 8V4",
    frontier: "m12 2 10 10-10 10L2 12zM8 12h8m-4-4v8",
    chatsettings: "M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4"
  };
  const toolIcon = (id, fallback) => toolIcons[id] ? `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"
    fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="${toolIcons[id]}"/></svg>` : E(fallback);
  const groups = [
    {title: "Project tools", ids: ["session", "files", "changes", "tasks", "terminal", "preview"], icon: "files", nav: projectStrip},
    {title: "Review & monitor", ids: ["lessons", "analytics", "modelvisualiser", "frontier"]},
    {title: "Configure", ids: ["chatsettings"]},
    {title: "More tools", ids: ["plan", "instructions", "computer", "brief", "system", "integrations", "devices", "appearance", "themes"], icon: "tasks"}
  ];
  for (const group of groups) {
    const section = document.createElement(group.icon ? "details" : "div");
    section.className = "rt-dock__group";
    const title = document.createElement(group.icon ? "summary" : "div");
    title.className = "rt-dock__section";
    if (group.icon) {
      title.title = group.title;
      title.setAttribute("aria-label", group.title);
      title.innerHTML = `<span class="rt-dock__sectionicon" aria-hidden="true">${toolIcon(group.icon)}</span><span class="rt-dock__sectionlabel">${E(group.title)}</span>`;
    } else title.textContent = group.title;
    const items = document.createElement("div");
    items.className = "rt-dock__items";
    section.append(title, items);
    (group.nav || strip).append(section);
    Object.assign(group, {section, items});
  }
  const addShortcut = (button, id) => {
    const group = groups.find(({ids}) => ids.includes(id)) || groups.at(-1);
    const position = group.ids.indexOf(id);
    const next = position < 0 ? null : [...group.items.children].find((b) => group.ids.indexOf(b.dataset.pane) > position);
    group.items.insertBefore(button, next || null);
  };

  // Draw the trash icon locally and reuse Strata's deletion and Undo on every row.
  function showChatTrash(row, entry) {
    let button = row.querySelector("[data-delete]");
    if (!button && entry && typeof W.deleteChat === "function") {
      const rename = row.querySelector("[data-rename]");
      if (!rename) return;
      button = document.createElement("button");
      button.type = "button";
      button.className = "st-btn st-btn--icon";
      button.dataset.delete = "";
      button.title = tr("sidebar.deleteShort", "Delete");
      button.setAttribute("aria-label", tr("sidebar.delete", "Delete this chat"));
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        W.deleteChat(entry);
      });
      rename.after(button);
    }
    if (!button) return;
    button.classList.add("rt-chat-trash");
    button.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor"
      stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M4 6h16M9 6V4h6v2M6 6l1 14h10l1-14M10 10v6m4-6v6"/>
    </svg>`;
  }
  if (typeof W.chatItem === "function") {
    const nativeChatItem = W.chatItem;
    W.chatItem = function (...args) {
      const row = nativeChatItem.apply(this, args);
      showChatTrash(row, args[0]);
      return row;
    };
  }
  const displayedChats = typeof chats !== "undefined" ? new Map(chats.map((entry) => [entry.id, entry])) : new Map();
  sidebar?.querySelectorAll("#sidebar-list .chat-item").forEach((row) => {
    showChatTrash(row, displayedChats.get(row.dataset.id));
  });

  let history = null, historyHead = null;
  const top = sidebar && document.createElement("div");
  const context = sidebar && document.createElement("div");
  if (context) {
    context.className = "rt-dock__context";
    context.innerHTML = `<div class="rt-code__projectrow"><button type="button" class="rt-dock__project" aria-label="Choose a Code project" hidden>
      <span class="rt-dock__projecticon" aria-hidden="true">${toolIcon("files")}</span><span class="rt-dock__projecttext">
        <strong></strong><small></small></span><span aria-hidden="true">▾</span></button>
      <button type="button" class="st-btn st-btn--icon rt-code__projectclose" data-dock-close-project
        title="Close project" aria-label="Close project" hidden>
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>
      </button></div>
      <button type="button" class="rt-dock__new" hidden><span aria-hidden="true">＋</span> New chat</button>`;
    const head = sidebar.querySelector(".sidebar-head");
    top.className = "rt-dock__top";
    sidebar.prepend(top);
    if (head?.parentElement === sidebar) top.append(head);
    top.append(context);
    const search = sidebar.querySelector("#sidebar-search");
    const list = sidebar.querySelector("#sidebar-list");
    const foot = sidebar.querySelector("#sidebar-foot");
    if (list?.parentElement === sidebar) {
      historyHead = document.createElement("div");
      historyHead.className = "rt-dock__history-head";
      historyHead.append(context.querySelector(".rt-dock__new"));
      if (search?.parentElement === sidebar) historyHead.append(search);
      top.append(historyHead);
      history = document.createElement("div");
      history.className = "rt-dock__history";
      top.after(history);
      history.append(list);
      if (foot?.parentElement === sidebar) history.append(foot);
    }
    context.querySelector(".rt-dock__project").addEventListener("click", () => W.StrataCode?.pickProject?.());
    context.querySelector("[data-dock-close-project]").addEventListener("click", async (event) => {
      const root = W.StrataCode?.project()?.root;
      if (!root) return;
      const close = event.currentTarget;
      await W.StrataCode.closeProject(root, close);
      if (close.hidden && mode() === "code") context.querySelector(".rt-dock__project").focus();
    });
    sidebar.querySelector(".rt-dock__new").addEventListener("click", () => {
      (document.getElementById("sidebar-new") || document.getElementById("new-btn"))?.click();
    });
  }

  const header = document.querySelector("header.st-header");
  const tabs = header?.querySelector(".st-tabs");
  const modeSwitch = tabs && document.querySelector(".rt-mode") && document.createElement("div");
  if (modeSwitch) {
    modeSwitch.className = "rt-dock__mode";
    modeSwitch.setAttribute("role", "group");
    modeSwitch.setAttribute("aria-label", "Alter mode");
    modeSwitch.innerHTML = `<button type="button" data-dock-mode="chat">Chat</button><button type="button" data-dock-mode="code">Code</button>`;
    tabs.before(modeSwitch);
    document.body.classList.add("rt-dock-mode");
    modeSwitch.addEventListener("click", (e) => {
      const b = e.target.closest("[data-dock-mode]");
      if (b) switchMode(b.dataset.dockMode);
    });
  }
  function switchMode(value) {
    const chat = tabs?.querySelector('.st-tab[data-tab="chat"]');
    if (chat && chat.getAttribute("aria-selected") !== "true") chat.click();
    document.querySelector(`.rt-mode [data-mode="${value}"]`)?.click();
  }
  const sessionShortcut = document.createElement("button");
  sessionShortcut.type = "button";
  sessionShortcut.className = "rt-sbstrip__btn rt-dock__session";
  sessionShortcut.dataset.pane = "session";
  sessionShortcut.title = "Session";
  sessionShortcut.innerHTML = `<span class="rt-sbstrip__icon" aria-hidden="true">${toolIcon("session")}</span><span class="rt-sbstrip__label">Session</span>`;
  addShortcut(sessionShortcut, "session");
  sessionShortcut.addEventListener("click", () => { if (current) hide(); switchMode("code"); });

  function updateSelection() {
    sessionShortcut.setAttribute("aria-pressed", String(mode() === "code" && !current));
  }
  function updateProject() {
    if (!context) return;
    const project = W.StrataCode?.project();
    const projectButton = context.querySelector(".rt-dock__project");
    projectButton.querySelector("strong").textContent = project ? (W.StrataCode.projectDisplayName?.(project.name) || project.name) : "Choose a project";
    projectButton.querySelector("small").textContent = project?.git?.branch || (project ? "Project folder" : "Open a folder");
    projectButton.title = project?.root || "";
    const close = context.querySelector("[data-dock-close-project]");
    close.hidden = mode() !== "code" || !project;
    if (project) close.setAttribute("aria-label", `Close project ${project.name}`);
  }
  function positionDock() {
    if (!sidebar) return;
    const projectTools = groups[0].section;
    if (sidebar.hidden) {
      if (projectTools.parentElement !== strip) strip.prepend(projectTools);
      if (strip.parentElement !== main) main.append(strip);
      return;
    }
    if (projectTools.parentElement !== projectStrip) projectStrip.append(projectTools);
    if (strip.parentElement !== sidebar) sidebar.append(strip);
    if (mode() === "code") top.after(projectStrip); else strip.before(projectStrip);
  }
  if (sidebar) new MutationObserver(positionDock).observe(sidebar, {attributes: true, attributeFilter: ["hidden"]});
  function syncDock() {
    const isCode = mode() === "code";
    if (modeSwitch) for (const b of modeSwitch.children) b.setAttribute("aria-pressed", String(b.dataset.dockMode === mode()));
    groups[0].section.open = isCode;
    if (context) {
      const nativeNew = document.getElementById("sidebar-new") || document.getElementById("new-btn");
      if (history) history.hidden = historyHead.hidden = isCode;
      context.hidden = !isCode && !!history;
      sidebar.querySelector(".rt-dock__new").hidden = isCode || !nativeNew;
      context.querySelector(".rt-dock__project").hidden = !isCode;
      sidebar.classList.toggle("rt-dock--new", !!nativeNew);
      sidebar.dataset.dockMode = mode();
      positionDock();
    }
    updateProject();
    updateSelection();
  }
  W.addEventListener("strata:project-info", updateProject);

  function register(p) {
    const el = document.createElement("div");
    el.className = "rt-sb__pane"; el.hidden = true; el.dataset.pane = p.id;
    body.append(el);
    const b = document.createElement("button");
    b.type = "button"; b.className = "rt-sbstrip__btn"; b.dataset.pane = p.id;
    b.title = p.title; b.setAttribute("aria-label", p.title);
    b.innerHTML = `<span class="rt-sbstrip__icon" aria-hidden="true">${toolIcon(p.id, p.icon)}</span><span class="rt-sbstrip__label">${E(p.title)}</span><span class="rt-sbstrip__badge" hidden></span>`;
    addShortcut(b, p.id);
    const entry = {...p, el, button: b};
    panels.set(p.id, entry);
    if (p.mount) p.mount(el);
    return entry;
  }
  function show(id) {
    const p = panels.get(id);
    if (!p) return;
    if (current && current !== p) { current.el.hidden = true; current.button.removeAttribute("aria-pressed"); if (current.hide) current.hide(); }
    current = p;
    p.el.hidden = false; side.hidden = false; p.button.setAttribute("aria-pressed", "true");
    const group = p.button.closest("details");
    if (group) group.open = true;
    updateSelection();
    side.querySelector(".rt-sb__title").textContent = p.title;
    side.querySelector(".rt-sb__sub").textContent = "";
    ls.set("open." + mode(), id);
    if (p.show) p.show();
  }
  function hide() {
    if (current) { current.el.hidden = true; current.button.removeAttribute("aria-pressed"); if (current.hide) current.hide(); }
    current = null; side.hidden = true; ls.set("open." + mode(), null);
    updateSelection();
  }
  const isOpen = (id) => !!current && current.id === id && !side.hidden;
  function badge(id, n) {
    const p = panels.get(id); if (!p) return;
    const b = p.button.querySelector(".rt-sbstrip__badge");
    b.hidden = !n; b.textContent = n > 99 ? "99+" : String(n || "");
  }
  const sub = (t) => { side.querySelector(".rt-sb__sub").textContent = t || ""; };
  for (const nav of new Set([projectStrip, strip])) {
    nav.addEventListener("click", (e) => {
      const b = e.target.closest("[data-pane]");
      if (b && panels.has(b.dataset.pane)) (isOpen(b.dataset.pane) ? hide() : show(b.dataset.pane));
    });
  }
  side.querySelector(".rt-sb__x").addEventListener("click", () => {
    const trigger = current?.button;
    hide();
    if (trigger?.getClientRects().length) trigger.focus({preventScroll: true});
    else if (phone()) document.querySelector(".rt-m__more")?.focus({preventScroll: true});
  });

  // Keep the saved preference when the window temporarily gets narrower.
  const grip = side.querySelector(".rt-sb__grip");
  const overlay = W.matchMedia("(max-width: 900px)");
  let preferredWidth = Number(ls.get("width", 380)) || 380;
  let drag = null;

  function widthLimits() {
    const rightRail = strip.parentElement === main ? Math.ceil(strip.getBoundingClientRect().width) : 0;
    const leftRail = !overlay.matches && sidebar ? Math.ceil(sidebar.getBoundingClientRect().width) : 0;
    const max = Math.max(1, main.clientWidth - rightRail - leftRail - (overlay.matches ? 0 : 48));
    side.style.setProperty("--rt-panel-right", rightRail + "px");
    return {min: Math.min(280, max), max};
  }

  function applyWidth() {
    const {min, max} = widthLimits();
    const width = Math.max(min, Math.min(max, Math.round(preferredWidth)));
    side.style.width = width + "px";
    grip.setAttribute("aria-valuemin", min);
    grip.setAttribute("aria-valuemax", max);
    grip.setAttribute("aria-valuenow", width);
    return width;
  }

  const resize = new ResizeObserver(applyWidth);
  for (const element of [main, strip, sidebar]) if (element) resize.observe(element);
  overlay.addEventListener("change", applyWidth);
  applyWidth();

  grip.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || drag) return;
    event.preventDefault();
    grip.setPointerCapture(event.pointerId);
    drag = {id: event.pointerId, x: event.clientX, width: side.offsetWidth};
    grip.dataset.dragging = "true";
  });
  grip.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    preferredWidth = drag.width + drag.x - event.clientX;
    preferredWidth = applyWidth();
  });
  function finishDrag(event) {
    if (drag?.id !== event.pointerId) return;
    ls.set("width", preferredWidth);
    drag = null;
    delete grip.dataset.dragging;
  }
  for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) grip.addEventListener(event, finishDrag);

  grip.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const {min, max} = widthLimits();
    const delta = (event.key === "ArrowLeft" ? 1 : -1) * (event.shiftKey ? 100 : 24);
    preferredWidth = event.key === "Home" ? min : event.key === "End" ? max : side.offsetWidth + delta;
    preferredWidth = applyWidth();
    ls.set("width", preferredWidth);
  });

  W.StrataSidebar = {register, show, hide, isOpen, badge, sub};

  // ================================================================== Tasks
  const ago = (t) => { const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`; };
  let lastOverview = null, jobRowsKey = "", logJob = null;
  const jobLabel = (j) => (j.project || j.cwd).split(/[\\/]/).filter(Boolean).at(-1) || j.cwd;
  async function jobRequest(path, body) {
    const response = await fetch(BASE + path, body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    } : {cache: "no-store"});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || String(response.status));
    return data;
  }
  async function showJobLog() {
    const job = logJob;
    if (!job) return;
    const output = tasks.el.querySelector("[data-job-log] pre");
    try {
      const data = await jobRequest("/agent/job-output?job=" + encodeURIComponent(job));
      if (logJob !== job) return;
      const text = (data.truncated ? "[Showing the last 64 KiB]\n" : "") + (data.output || "Waiting for output…");
      if (output.textContent !== text) output.textContent = text;
    } catch (err) {
      if (logJob === job) output.textContent = err.message;
    }
  }
  const tasks = register({id: "tasks", icon: "☰", title: "Tasks", mount(el) {
    el.innerHTML = `<div class="rt-sb__sec">Sessions</div><div data-t="sessions"></div>
      <div class="rt-sb__sec">Helpers</div><div data-t="helpers"></div>
      <div class="rt-sb__sec">Project runs and background jobs</div><div data-t="jobs"></div>
      <section class="rt-job__log" data-job-log hidden>
        <div class="rt-job__actions"><b></b><button type="button" class="rt-f__btn" data-job-log-close>Close log</button></div>
        <pre class="rt-term__out" tabindex="0"></pre>
      </section>
      <div class="rt-sb__sec">GPU</div><div data-t="gpu"></div>`;
    el.addEventListener("click", async (e) => {
      const log = el.querySelector("[data-job-log]");
      if (e.target.closest("[data-job-log-close]")) { log.hidden = true; logJob = null; return; }
      const s = e.target.closest("[data-open-session]");
      if (s && W.StrataCode && W.StrataCode.openSession) return W.StrataCode.openSession(s.dataset.root, s.dataset.openSession);
      const action = e.target.closest("[data-job-action]");
      const job = action && lastOverview?.jobs.find((j) => j.id === action.dataset.job);
      if (!job) return;
      const {jobAction, url} = action.dataset;
      if (jobAction === "preview") return W.StrataPreview?.open(job.id, url);
      if (jobAction === "logs") {
        logJob = job.id;
        log.querySelector("b").textContent = `${jobLabel(job)} · ${job.id}`;
        log.querySelector("pre").textContent = "Loading log…";
        log.hidden = false;
        return showJobLog();
      }
      if (!confirm(`Stop this job in ${jobLabel(job)}?\n${job.command}\n${job.cwd}`)) return;
      action.disabled = true;
      try {
        await jobRequest("/agent/job-stop", {job: job.id});
        lastOverview = await jobRequest("/agent/overview");
        drawTasks(lastOverview);
      } catch (err) {
        if (typeof toast === "function") toast("warn", "Could not stop job", err.message);
      } finally { action.disabled = false; }
    });
  }});
  function drawTasks(d) {
    const el = tasks.el;
    el.querySelector('[data-t="sessions"]').innerHTML = d.sessions.length ? d.sessions.map((x) => `
      <button type="button" class="rt-sbrow" data-open-session="${E(x.id)}" data-root="${E(x.root)}">
        <span class="rt-dot ${x.running ? "rt-dot--on" : ""}"></span>
        <span class="rt-sbrow__main"><b>${E(x.title)}</b><span>${E(x.project)} · ${x.running ? E(x.phase || "working") : "finished " + ago(x.finished)}</span></span>
        <span class="rt-sbrow__side">${x.steps} steps</span></button>`).join("") : `<div class="rt-sb__empty">No Code mode sessions yet.</div>`;
    el.querySelector('[data-t="helpers"]').innerHTML = d.helpers.length ? d.helpers.map((x) => `
      <div class="rt-sbrow"><span class="rt-dot ${x.running ? "rt-dot--on" : ""}"></span>
        <span class="rt-sbrow__main"><b>${E({explore: "Explore", plan: "Plan", worker: "Worker"}[x.kind] || x.kind)} · ${E(x.title)}</b>
        <span>${x.running ? E(x.phase || "working") : "finished " + ago(x.finished)}${x.branch ? " · ⎇ " + E(x.branch) : ""}</span></span>
        <span class="rt-sbrow__side">${x.steps} steps</span></div>`).join("") : `<div class="rt-sb__empty">None right now.</div>`;
    const key = JSON.stringify(d.jobs);
    if (key !== jobRowsKey) {
      jobRowsKey = key;
      el.querySelector('[data-t="jobs"]').innerHTML = d.jobs.length ? d.jobs.map((j) => `
        <div class="rt-job">
          <div class="rt-sbrow"><span class="rt-dot ${j.running ? "rt-dot--on" : ""}"></span>
            <span class="rt-sbrow__main"><b title="${E(j.project || j.cwd)}">${E(jobLabel(j))}${j.branch ? " · " + E(j.branch) : ""}</b>
            <span title="${E(j.cwd)}">${E(j.cwd)}</span><span class="rt-mono" title="${E(j.command)}">${E(j.command)}</span>
            <span>${E(j.id)} · ${j.running ? "Running" : j.stopped ? "Stopped" : "Exit " + E(j.exit)} · started ${ago(j.started)}</span></span>
          </div>
          ${(j.artifacts || []).map((path) => `<div class="rt-job__artifact">Artifact <code>${E(path)}</code></div>`).join("")}
          <div class="rt-job__actions">
            ${(j.previews || []).map((p) => p.conflict ? `<span>Port ${E(p.port)} reported by multiple jobs</span>` :
              `<button type="button" class="rt-f__btn" data-job-action="preview" data-job="${E(j.id)}" data-url="${E(p.url)}" title="${E(p.url)}">Preview ${E(p.port)}</button>`).join("")}
            <button type="button" class="rt-f__btn" data-job-action="logs" data-job="${E(j.id)}">Logs</button>
            ${j.running ? `<button type="button" class="rt-f__btn" data-job-action="stop" data-job="${E(j.id)}">Stop</button>` : ""}
          </div>
        </div>`).join("") : `<div class="rt-sb__empty">No project runs or background jobs.</div>`;
    }
    const running = d.sessions.filter((x) => x.running).length + d.helpers.filter((x) => x.running).length + d.jobs.filter((j) => j.running).length;
    badge("tasks", running);
    if (isOpen("tasks")) sub(running ? `${running} running` : "");
  }
  function drawGpu() {
    const m = typeof lastMetrics !== "undefined" ? lastMetrics : null;
    const el = tasks.el.querySelector('[data-t="gpu"]');
    if (!m || !m.live) { el.innerHTML = `<div class="rt-sb__empty">No model loaded.</div>`; return; }
    const lv = m.live, st = {generating: "answering", prefill: "reading a prompt", reading: "reading a prompt", idle: "idle"}[lv.state] || lv.state || "idle";
    el.innerHTML = `<div class="rt-sbrow"><span class="rt-dot ${lv.state && lv.state !== "idle" ? "rt-dot--on" : ""}"></span>
      <span class="rt-sbrow__main"><b>${E((m.engine && m.engine.model) || "model")}</b><span>${E(st)}${lv.queued ? ` · ${lv.queued} waiting` : ""}${lv.tok_s ? ` · ${Math.round(lv.tok_s)} tok/s` : ""}</span></span></div>`;
  }
  async function pollTasks() {
    try {
      const r = await fetch(BASE + "/agent/overview", {cache: "no-store"});
      if (r.ok) { lastOverview = await r.json(); drawTasks(lastOverview); }
    } catch (e) {}
    drawGpu();
    if (isOpen("tasks") && logJob) await showJobLog();
    const busyNow = lastOverview && (lastOverview.sessions.some((x) => x.running) || lastOverview.jobs.some((j) => j.running));
    setTimeout(pollTasks, isOpen("tasks") || busyNow ? 1500 : 5000);
  }

  // ================================================================== Terminal (the panel richtext-terminal.js built)
  const term = register({id: "terminal", icon: "⌨", title: "Terminal", mount(el) {
    const p = document.querySelector(".rt-term");
    if (p) { el.append(p); p.hidden = false; p.classList.add("rt-term--docked"); }
    const tb = document.querySelector(".rt-term__toggle");
    if (tb) tb.hidden = true;                                  // the tool navigation opens it now
  }, show() { const b = term.el.querySelector(".rt-term__body"); if (b) b.scrollTop = 0; }});   // newest run is at the top
  W.addEventListener("strata:terminal-open", () => { if (!isOpen("terminal")) show("terminal"); });
  setInterval(() => { const n = document.querySelectorAll(".rt-term__chip--running").length; badge("terminal", n); }, 1000);

  // ================================================================== Changes (Code mode's Git panel)
  const changes = register({id: "changes", icon: "⎇", title: "Changes", mount(el) {
    el.innerHTML = `<div class="rt-sb__empty" data-c="none">Open a project in Code mode to see its changes.</div>`;
    const g = document.querySelector(".rt-git");
    if (g) { el.append(g); g.hidden = false; g.classList.add("rt-git--docked"); }
  }, show() {
    const has = W.StrataCode && W.StrataCode.project();
    changes.el.querySelector('[data-c="none"]').hidden = !!has;
    const g = changes.el.querySelector(".rt-git"); if (g) g.hidden = !has;
    if (has && W.StrataCode.gitLoad) W.StrataCode.gitLoad();
  }});
  W.addEventListener("strata:git-open", () => show("changes"));
  W.addEventListener("strata:project-changed", () => { if (isOpen("changes")) changes.show(); });

  // ================================================================== Plan (task list, mode, file changes of the open session)
  const plan = register({id: "plan", icon: "☑", title: "Plan", mount(el) {
    el.innerHTML = `<div data-p="body"><div class="rt-sb__empty">Open a Code mode session to see its plan and progress.</div></div>`;
  }, show: () => drawPlan()});
  function drawPlan() {
    const c = W.StrataCode;
    const st = c && c.state ? c.state() : null;
    const box = plan.el.querySelector('[data-p="body"]');
    if (!st || !st.session) { box.innerHTML = `<div class="rt-sb__empty">Open a Code mode session to see its plan and progress.</div>`; badge("plan", 0); return; }
    const mark = {done: "☑", in_progress: "▶", pending: "☐"};
    const todos = st.todos || [];
    const ch = (st.changes || []);
    const fp = st.plan;
    const fpHtml = fp ? `<div class="rt-sb__sec">Frontier plan</div><div class="rt-sb__empty" style="color:var(--st-ink)">${E(fp.summary)}</div>
      <ol class="rt-sb__ol">${(fp.steps || []).map((x) => `<li>${E(x)}</li>`).join("")}</ol>
      ${(fp.tests || []).length ? `<div class="rt-sb__sec">Acceptance tests · ${E(fp.status || "")}</div>` + fp.tests.map((t) => `<div class="rt-sbrow"><span class="rt-dot ${t.status === "passed" ? "rt-dot--on" : t.status === "failed" ? "rt-dot--bad" : ""}"></span><span class="rt-sbrow__main"><b class="rt-mono">${E(t.path)}</b><span>${E(t.status)} · ${E(t.covers)}</span></span></div>`).join("") : ""}` : "";
    box.innerHTML = fpHtml + `<div class="rt-sb__sec">Mode</div><div class="rt-sbrow"><span class="rt-sbrow__main"><b>${E({ask: "Ask every time", accept: "Accept edits", plan: "Plan (read-only)"}[st.mode] || st.mode)}</b></span></div>
      <div class="rt-sb__sec">Tasks ${todos.length ? `· ${todos.filter((t) => t.status === "done").length}/${todos.length}` : ""}</div>
      ${todos.length ? todos.map((t) => `<div class="rt-todo rt-todo--${E(t.status)}">${mark[t.status] || "☐"} ${E(t.text)}</div>`).join("") : `<div class="rt-sb__empty">Qwen keeps a task list here for multi-step work.</div>`}
      <div class="rt-sb__sec">Files changed in this session</div>
      ${ch.length ? ch.map((x) => `<div class="rt-sbrow"><span class="rt-sbrow__main"><b class="rt-mono">${E(x.path)}</b><span>${x.created ? "created" : "edited"}${x.undone ? " · undone" : ""}</span></span></div>`).join("")
                  : `<div class="rt-sb__empty">No changes yet.</div>`}`;
    badge("plan", todos.filter((t) => t.status !== "done").length);
  }
  setInterval(() => { if (isOpen("plan")) drawPlan(); else { const st = W.StrataCode && W.StrataCode.state && W.StrataCode.state(); badge("plan", st && st.todos ? st.todos.filter((t) => t.status !== "done").length : 0); } }, 1500);

  // ================================================================== System (from Strata's own metrics)
  const sys = register({id: "system", icon: "▤", title: "System", mount(el) { el.innerHTML = `<div data-s="body"></div>`; }, show: () => drawSystem()});
  const gb = (b) => (b / 1073741824).toFixed(1);
  function meter(label, used, total, unit, warn) {
    const pct = total ? Math.min(100, (100 * used) / total) : 0;
    return `<div class="rt-meter"><div class="rt-meter__top"><span>${E(label)}</span><span>${E(unit)}</span></div>
      <div class="rt-meter__bar"><div style="width:${pct.toFixed(1)}%" class="${pct >= warn ? "rt-meter--warn" : ""}"></div></div></div>`;
  }
  function drawSystem() {
    const m = typeof lastMetrics !== "undefined" ? lastMetrics : null;
    const box = sys.el.querySelector('[data-s="body"]');
    if (!m || !m.hardware) { box.innerHTML = `<div class="rt-sb__empty">Waiting for Strata's measurements…</div>`; return; }
    const h = m.hardware, e = m.engine || {}, lv = m.live || {};
    const ctx = e.max_context || 0, used = (lv.prompt_total || 0) + (lv.generated || 0);
    let html = "";
    if (h.gpu_mem_total) html += meter("GPU memory", h.gpu_mem_used, h.gpu_mem_total, `${gb(h.gpu_mem_used)} / ${gb(h.gpu_mem_total)} GB`, 92);
    if (h.ram_total) html += meter("RAM", h.ram_used, h.ram_total, `${gb(h.ram_used)} / ${gb(h.ram_total)} GB`, 90);
    if (h.gpu_temp != null) html += meter("GPU temperature", h.gpu_temp, 90, `${Math.round(h.gpu_temp)} °C`, 89);
    if (h.gpu_util != null) html += meter("GPU busy", h.gpu_util, 100, `${Math.round(h.gpu_util)} %`, 101);
    if (ctx && used) html += meter("Context of this request", used, ctx, `${Math.round(used / 1000)}K / ${Math.round(ctx / 1024)}K`, 85);
    html += `<div class="rt-sb__sec">Model</div><div class="rt-sbrow"><span class="rt-sbrow__main"><b>${E(e.model || "–")}</b>
      <span>${ctx ? Math.round(ctx / 1024) + "K context · " : ""}${E(lv.state || "idle")}${lv.tok_s ? " · " + Math.round(lv.tok_s) + " tok/s" : ""}</span></span></div>`;
    box.innerHTML = html;
    const vramPct = h.gpu_mem_total ? (100 * h.gpu_mem_used) / h.gpu_mem_total : 0;
    badge("system", vramPct >= 97 || (h.gpu_temp || 0) >= 85 ? "!" : 0);
    if (isOpen("system")) sub(vramPct >= 97 ? "GPU memory nearly full" : "");
  }
  setInterval(() => { drawSystem(); }, 2000);

  // ================================================================== start: the panel last open in this mode
  const phone = () => W.matchMedia("(max-width: 720px)").matches;      // on a phone a panel covers the chat: open only on a tap
  W.addEventListener("strata:mode", () => {
    syncDock();
    const id = ls.get("open." + mode(), null);
    if (id && panels.has(id) && !phone()) show(id); else hide();
  });
  syncDock();
  // Files and other add-ons register after this script. Restore their saved panel after registration.
  setTimeout(() => {
    const first = ls.get("open." + mode(), null);
    if (!current && first && panels.has(first) && !phone()) show(first);
  }, 0);
  pollTasks();
})(window);
