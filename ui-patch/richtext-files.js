// richtext-files.js - M7: the Files and Preview panels of the right sidebar (local add-on).
// Files: a read-only view of the open project with folder browsing, search and a line-numbered viewer. Step
//   cards in Code mode ("Read calc.py", "Edit test_calc.py") open the file here.
// Preview: pages Qwen made (mockups, designs: shown the moment they are made, and again when they change), and your app running on this PC (a background job that serves http://localhost:PORT), shown in a sandboxed frame
//   that can only load local addresses (Strata's page header allows nothing else). It opens by itself the first time a
//   job starts serving.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const BASE = window.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  async function api(path) {
    const r = await fetch(BASE + path, {cache: "no-store"});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const proj = () => W.StrataCode && W.StrataCode.project && W.StrataCode.project();
  const LANG = {py: "python", js: "javascript", mjs: "javascript", ts: "typescript", tsx: "typescript", jsx: "javascript", json: "json",
                md: "markdown", html: "xml", htm: "xml", xml: "xml", svg: "xml", css: "css", scss: "scss", ps1: "powershell", sh: "bash",
                bat: "dos", cmd: "dos", yml: "yaml", yaml: "yaml", toml: "ini", ini: "ini", rs: "rust", go: "go", java: "java",
                kt: "kotlin", cs: "csharp", cpp: "cpp", c: "c", h: "c", rb: "ruby", php: "php", sql: "sql", lua: "lua", swift: "swift"};

  // ================================================================== Files
  let cwd = ".", openPath = null, filesRoot = null, fileView = "browse", fileRequest = 0, searchRequest = 0;
  let testNotice = null, noticeRequest = 0, pendingNotice = null;
  const canAddReference = () => W.StrataCode?.mode() === "code" && typeof W.StrataCode.addFileReference === "function";
  const files = W.StrataSidebar.register({id: "files", icon: "▦", title: "Files", mount(el) {
    el.innerHTML = `<div class="rt-files__test-notice" data-files-test-notice hidden></div>
      <div class="rt-files__modes" role="group" aria-label="Files view">
        <button type="button" class="rt-f__btn" data-files-mode="browse" aria-pressed="true">Browse</button>
        <button type="button" class="rt-f__btn" data-files-mode="search" aria-pressed="false">Search project</button>
      </div>
      <div class="rt-files__bar" data-files-browse><input class="st-input rt-files__filter" aria-label="Filter this folder" placeholder="Filter this folder" spellcheck="false"></div>
      <form data-files-search hidden>
        <div class="rt-files__bar"><input type="search" name="query" class="st-input" aria-label="Search project" placeholder="Search the project" maxlength="200" spellcheck="false" required></div>
        <div class="rt-files__bar"><select name="mode" class="rt-f__sel" aria-label="Search in"><option value="text">Contents</option><option value="name">File names</option></select>
          <button type="submit" class="rt-f__btn rt-f__btn--main">Search</button></div>
      </form>
      <div data-files-results hidden><div class="rt-files__meta" role="status" data-files-status></div><div data-files-matches></div></div>
      <div class="rt-files__crumbs"></div><div class="rt-files__list"></div><div class="rt-files__view"></div>`;
    el.querySelector(".rt-files__filter").addEventListener("input", (e) => {
      const q = e.target.value.toLowerCase();
      for (const b of el.querySelectorAll(".rt-files__list [data-name]")) b.hidden = q && !b.dataset.name.toLowerCase().includes(q);
    });
    el.querySelector("[data-files-search]").addEventListener("submit", (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      searchProject(form.elements.query.value.trim(), form.elements.mode.value);
    });
    el.addEventListener("click", (e) => {
      const test = e.target.closest("[data-files-verification]");
      if (test) return actOnTestNotice(test.dataset.filesVerification);
      const tab = e.target.closest("[data-files-mode]");
      if (tab) return tab.dataset.filesMode === "search" ? showSearch(true) : listDir(cwd);
      if (e.target.closest("[data-files-back]") && syncFilesProject()) return showSearch(true);
      const add = e.target.closest("[data-files-add]");
      if (add && canAddReference()) {
        return W.StrataCode.addFileReference(filesRoot, add.dataset.filesAdd, Number(add.dataset.line));
      }
      const d = e.target.closest("[data-dir]"); if (d) return listDir(d.dataset.dir);
      const match = e.target.closest("[data-files-match]");
      if (match && proj()?.root === filesRoot) return openFile(match.dataset.filesMatch, Number(match.dataset.line) || null, true);
      const f = e.target.closest("[data-file]"); if (f) return openFile(f.dataset.file);
    });
  }, show: () => { syncFilesProject(); if (!openPath && fileView === "browse") listDir(cwd); refreshTestNotice(); }});

  function drawTestNotice() {
    const el = files.el.querySelector("[data-files-test-notice]");
    const summary = JSON.stringify([testNotice, pendingNotice === testNotice?.session]);
    if (el.dataset.summary === summary) return;
    el.dataset.summary = summary;
    el.hidden = !testNotice;
    if (!testNotice) { el.innerHTML = ""; return; }
    const names = (paths) => paths.map((path) => `<code>${E(path)}</code>`).join(", ");
    const changed = testNotice.changed;
    const title = changed.length ? "Files changed since this test passed" : "Files changed during this test";
    const pending = pendingNotice === testNotice.session;
    el.innerHTML = `<div><strong>${title}</strong><div>${names(changed.length ? changed : testNotice.during)}</div>
      ${changed.length && testNotice.during.length ? `<div>Changed during the test · ${names(testNotice.during)}</div>` : ""}
      <div class="rt-files__meta">Code session · ${E(testNotice.title)}</div></div>
      <div class="rt-files__test-actions">
        <button type="button" class="rt-f__btn rt-f__btn--main" data-files-verification="rerun"${pending || testNotice.busy || !testNotice.can_run ? " disabled" : ""}>Re-run tests</button>
        <button type="button" class="rt-f__btn" data-files-verification="open"${pending ? " disabled" : ""}>Open verification</button>
      </div>`;
  }

  async function refreshTestNotice() {
    if (!filesRoot || !W.StrataSidebar.isOpen("files") || document.hidden) return;
    const root = filesRoot, request = ++noticeRequest;
    try {
      const result = await api(`/agent/project-test-notice?project=${encodeURIComponent(root)}`);
      if (request === noticeRequest && root === filesRoot) {
        testNotice = result.notice;
        drawTestNotice();
      }
    } catch (e) {
      if (request === noticeRequest && root === filesRoot) { testNotice = null; drawTestNotice(); }
    }
  }

  async function actOnTestNotice(action) {
    if (!testNotice || pendingNotice || proj()?.root !== filesRoot) return;
    if (action === "rerun" && (testNotice.busy || !testNotice.can_run)) return;
    const target = {project: filesRoot, session: testNotice.session, test: testNotice.id, card: testNotice.card};
    pendingNotice = target.session;
    drawTestNotice();
    try {
      if (action === "open") await W.StrataCode.openVerification(target);
      else await W.StrataCode.rerunVerification(target);
    } catch (e) {
      if (typeof toast === "function") toast("warn", action === "open" ? "Could not open Verification" : "Could not request approval", e.message);
    } finally {
      pendingNotice = null;
      await refreshTestNotice();
      drawTestNotice();
    }
  }
  setInterval(refreshTestNotice, 3000);

  function syncFilesProject() {
    const project = proj(), root = project?.root || null;
    if (root === filesRoot) return project;
    const el = files.el;
    filesRoot = root;
    cwd = ".";
    openPath = null;
    fileRequest++;
    searchRequest++;
    noticeRequest++;
    testNotice = null;
    drawTestNotice();
    el.querySelector(".rt-files__filter").value = "";
    el.querySelector("[data-files-search]").reset();
    el.querySelector("[data-files-status]").textContent = "";
    el.querySelector("[data-files-matches]").innerHTML = "";
    el.querySelector(".rt-files__crumbs").innerHTML = "";
    el.querySelector(".rt-files__list").innerHTML = "";
    el.querySelector(".rt-files__view").innerHTML = "";
    setFilesView("browse");
    return project;
  }
  W.addEventListener("strata:project-changed", () => {
    syncFilesProject();
    if (W.StrataSidebar.isOpen("files")) { listDir(cwd); refreshTestNotice(); }
  });
  W.addEventListener("strata:mode", () => {
    const show = canAddReference();
    for (const button of files.el.querySelectorAll("[data-files-add]")) button.hidden = !show;
  });

  function setFilesView(mode, viewing = false) {
    fileView = mode;
    const el = files.el, browse = mode === "browse";
    for (const b of el.querySelectorAll("[data-files-mode]")) b.setAttribute("aria-pressed", String(b.dataset.filesMode === mode));
    el.querySelector("[data-files-browse]").hidden = !browse || viewing;
    el.querySelector("[data-files-search]").hidden = browse;
    el.querySelector("[data-files-results]").hidden = browse || viewing;
    el.querySelector(".rt-files__crumbs").hidden = !browse && !viewing;
    el.querySelector(".rt-files__list").hidden = !browse || viewing;
    el.querySelector(".rt-files__view").hidden = !viewing;
  }
  function showSearch(focus = false) {
    const project = syncFilesProject();
    fileRequest++;
    openPath = null;
    setFilesView("search");
    if (!project) files.el.querySelector("[data-files-status]").textContent = "Open a project in Code mode first.";
    W.StrataSidebar.sub(project?.name || "");
    if (focus) files.el.querySelector("[data-files-search] input").focus();
  }
  async function searchProject(query, mode) {
    const project = syncFilesProject();
    showSearch();
    if (!project) return;
    const el = files.el, status = el.querySelector("[data-files-status]"), matches = el.querySelector("[data-files-matches]");
    matches.innerHTML = "";
    const request = ++searchRequest;
    if (!query) { status.textContent = "Enter a search term."; return; }
    status.textContent = `Searching ${project.name}…`;
    try {
      const params = new URLSearchParams({project: project.root, query, mode});
      const data = await api(`/agent/file-search?${params}`);
      if (request !== searchRequest || proj()?.root !== project.root) return;
      const n = data.matches.length;
      status.textContent = [n ? `${n} ${n === 1 ? "match" : "matches"}` : "No matches found",
        data.limit === "matches" ? "Stopped at 100 matches. Try a more specific search." : "",
        data.limit === "time" ? "Search time limit reached. Results may be incomplete." : "",
        data.shortened ? `${data.shortened} large ${data.shortened === 1 ? "file was" : "files were"} searched only up to 400 KB.` : "",
        data.unreadable ? `${data.unreadable} items could not be read.` : ""].filter(Boolean).join(" · ");
      const showAdd = canAddReference();
      matches.innerHTML = data.matches.map((hit) => {
        const path = E(hit.path), line = hit.line ? ` data-line="${E(hit.line)}"` : "";
        const label = E(`Add ${hit.path}${hit.line ? `, line ${hit.line},` : ""} to Code prompt`);
        return `<div class="rt-files__result">
          <button type="button" class="rt-files__match" data-files-match="${path}"${line}>
            <span class="rt-files__match-path">${path}${hit.line ? ` <small>Line ${E(hit.line)}</small>` : ""}</span>
            ${hit.snippet ? `<span class="rt-files__match-text">${E(hit.snippet)}</span>` : ""}</button>
          <button type="button" class="rt-f__btn rt-files__add" data-files-add="${path}"${line} aria-label="${label}"${showAdd ? "" : " hidden"}>Add to Code prompt</button>
        </div>`;
      }).join("");
    } catch (e) {
      if (request === searchRequest && proj()?.root === project.root) status.textContent = e.message;
    }
  }
  async function listDir(path) {
    const p = syncFilesProject(), el = files.el, request = ++fileRequest;
    openPath = null;
    setFilesView("browse");
    if (!p) { el.querySelector(".rt-files__list").innerHTML = `<div class="rt-sb__empty">Open a project in Code mode to browse its files.</div>`; return; }
    try {
      const d = await api(`/agent/tree?project=${encodeURIComponent(p.root)}&path=${encodeURIComponent(path)}`);
      if (request !== fileRequest || proj()?.root !== p.root) return;
      cwd = d.path;
      const parts = d.path === "." ? [] : d.path.split("/");
      el.querySelector(".rt-files__crumbs").innerHTML = `<button type="button" data-dir=".">${E(p.name)}</button>` +
        parts.map((x, i) => ` / <button type="button" data-dir="${E(parts.slice(0, i + 1).join("/"))}">${E(x)}</button>`).join("");
      const up = d.path === "." ? "" : `<button type="button" class="rt-files__item" data-dir="${E(parts.slice(0, -1).join("/") || ".")}" data-name="..">⬆ ..</button>`;
      el.querySelector(".rt-files__list").innerHTML = up +
        d.dirs.map((n) => `<button type="button" class="rt-files__item" data-dir="${E((d.path === "." ? "" : d.path + "/") + n)}" data-name="${E(n)}">📁 ${E(n)}</button>`).join("") +
        d.files.map((f) => `<button type="button" class="rt-files__item" data-file="${E((d.path === "." ? "" : d.path + "/") + f.name)}" data-name="${E(f.name)}">📄 ${E(f.name)}<span>${f.size < 1024 ? f.size + " B" : Math.round(f.size / 1024) + " KB"}</span></button>`).join("");
      el.querySelector(".rt-files__filter").dispatchEvent(new Event("input"));
      W.StrataSidebar.sub(d.path === "." ? p.root : d.path);
    } catch (e) {
      if (request === fileRequest && proj()?.root === p.root) el.querySelector(".rt-files__list").innerHTML = `<div class="rt-sb__empty">${E(e.message)}</div>`;
    }
  }
  async function openFile(path, line, fromSearch = false, origin = null) {
    const p = syncFilesProject(), el = files.el;
    if (!p) return;
    if (!W.StrataSidebar.isOpen("files")) W.StrataSidebar.show("files");
    const request = ++fileRequest;
    try {
      const d = await api(`/agent/file?project=${encodeURIComponent(p.root)}&path=${encodeURIComponent(path)}`);
      if (request !== fileRequest || proj()?.root !== p.root || !W.StrataSidebar.isOpen("files") ||
          (origin && !origin.isConnected)) return;
      openPath = d.path;
      const ext = (d.path.split(".").pop() || "").toLowerCase(), lang = LANG[ext];
      let html = E(d.text);
      if (W.hljs && d.text.length < 300000) {
        try { html = lang && W.hljs.getLanguage(lang) ? W.hljs.highlight(d.text, {language: lang, ignoreIllegals: true}).value : html; } catch (e) {}
      }
      let lines = html.split("\n");
      // A highlight spanning multiple lines would nest the line-number wrappers.
      if (lines.some((row) => (row.match(/<span\b/g) || []).length !== (row.match(/<\/span>/g) || []).length)) {
        lines = E(d.text).split("\n");
      }
      const dir = d.path.includes("/") ? d.path.slice(0, d.path.lastIndexOf("/")) : ".";
      setFilesView(fromSearch ? "search" : "browse", true);
      const back = fromSearch ? `<button type="button" data-files-back>← Back to search results</button>`
        : `<button type="button" data-dir="${E(dir)}">← ${E(dir === "." ? p.name : dir)}</button>`;
      el.querySelector(".rt-files__crumbs").innerHTML = `${back} / <b>${E(d.path.split("/").pop())}</b>`;
      const viewer = el.querySelector(".rt-files__view");
      const missing = line && line > lines.length;
      const rows = lines.map((text, i) => {
        const hit = i + 1 === line;
        return `<span class="rt-files__ln${hit ? " rt-files__ln--hit" : ""}"${hit ? ' tabindex="-1"' : ""} data-line="${i + 1}"><i>${i + 1}</i>${text || " "}</span>`;
      });
      viewer.innerHTML = `${origin ? '<div class="rt-files__reply"><button type="button" class="rt-f__btn">← Back to reply</button></div>' : ""}
        <div class="rt-files__meta">${E(d.path)} · ${lines.length} lines${d.cut ? " · only the first 400 KB" : ""} · read-only</div>
        ${missing ? `<div class="rt-files__meta" role="status" tabindex="-1">Line ${line} is outside ${d.cut ? "the portion shown" : "the current file"}.</div>` : ""}
        <pre class="rt-files__code hljs">${rows.join("\n")}</pre>`;
      viewer.querySelector(".rt-files__reply button")?.addEventListener("click", () => {
        W.StrataSidebar.hide();
        if (!origin.isConnected) return;
        origin.focus({preventScroll: true});
        origin.scrollIntoView({block: "nearest"});
      });
      W.StrataSidebar.sub(d.path);
      const target = line && viewer.querySelector(missing ? '[role="status"]' : `[data-line="${line}"]`);
      if (target) {
        target.scrollIntoView({block: "center"});
        if (fromSearch || origin) target.focus({preventScroll: true});
      }
    } catch (e) {
      if (request === fileRequest && proj()?.root === p.root && typeof toast === "function") toast("warn", "Could not open the file", e.message);
    }
  }
  // step cards link here: clicking the file name in "Read calc.py" or "Edit x.py" opens it
  document.addEventListener("click", (e) => {
    const sum = e.target.closest(".rt-c--tool .rt-c__sum");
    if (!sum) return;
    const card = sum.closest(".rt-c--tool"), label = card.querySelector("summary b")?.textContent || "";
    if (!/^(Read|Edit|Write)$/.test(label)) return;
    e.preventDefault(); e.stopPropagation();
    const m = sum.textContent.trim();
    if (m) openFile(m.replace(/\\/g, "/"));
  }, true);
  W.StrataFiles = {openFile, openReplyFile: (path, line, origin) => openFile(path, line, false, origin)};

  // ================================================================== Preview
  let url = null, job = null, opened = false, width = "full";
  const previewKey = "strata.preview.job";
  const remote = new URL(BASE, location.href).pathname === "/th";
  const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?([/?#].*)?$/i;
  function savePreview(p) {
    try {
      if (p) sessionStorage.setItem(previewKey, JSON.stringify(p));
      else sessionStorage.removeItem(previewKey);
    } catch (err) {}
  }
  const prev = W.StrataSidebar.register({id: "preview", icon: "▣", title: "Preview", mount(el) {
    el.innerHTML = `<div class="rt-pv__bar"><input class="st-input rt-pv__url" placeholder="http://localhost:5173" spellcheck="false">
        <button type="button" class="rt-f__btn" data-pv-go>Show</button><button type="button" class="rt-f__btn" data-pv-reload title="Reload">⟳</button>
        <button type="button" class="rt-f__btn" data-pv-width title="Switch between full width and a phone-sized view">📱</button>
        <button type="button" class="rt-f__btn" data-pv-open title="Open in your browser">↗</button></div>
      <div class="rt-pv__found"></div><div class="rt-pv__pages"></div>
      <div class="rt-pv__frame"><div class="rt-sb__empty">Ask Qwen for a mockup or a design and it shows here. So does your own app when it runs as a background job (for example "npm run dev"). You can also type a local address above. Only addresses on this PC can be shown.</div></div>`;
    el.addEventListener("click", (e) => {
      const t = e.target.closest("button"); if (!t) return;
      if (t.hasAttribute("data-pv-go")) go(el.querySelector(".rt-pv__url").value.trim());
      else if (t.hasAttribute("data-pv-reload")) { const f = el.querySelector("iframe"); if (f) f.src = f.src; }
      else if (t.hasAttribute("data-pv-width")) { width = width === "full" ? "phone" : "full"; el.querySelector(".rt-pv__frame").classList.toggle("rt-pv--phone", width === "phone"); }
      else if (t.hasAttribute("data-pv-open")) { if (url) W.open(url, "_blank", "noopener"); }
      else if (t.dataset.pvPage) { const p = (pages || []).find((x) => x.id === t.dataset.pvPage); if (p) showPage(p); }
      else if (t.dataset.pvUrl) go(t.dataset.pvUrl, t.dataset.pvJob);
    });
    el.querySelector(".rt-pv__url").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(e.target.value.trim()); } });
  }});
  W.StrataPreview = {
    open(id, address) { W.StrataSidebar.show("preview"); go(address, id); },
    async openPage(id) {
      try {
        const page = (await api("/pages/list")).pages.find((p) => p.id === id);
        if (!page) throw new Error("This preview file is unavailable.");
        W.StrataSidebar.show("preview");
        showPage(page);
      } catch (error) { if (typeof toast === "function") toast("warn", "Preview unavailable", error.message); }
    },
  };
  function go(u, id = null, generated = false) {
    if (!u) return;
    if (!generated) shownPage = null;
    if (!/^https?:/i.test(u)) u = "http://" + u;
    if (!LOCAL.test(u)) { if (typeof toast === "function") toast("warn", "Local addresses only", "The preview shows apps running on this PC (localhost or 127.0.0.1)."); return; }
    const box = prev.el.querySelector(".rt-pv__frame");
    if (remote && !generated) {
      url = job = null;
      opened = true;
      W.StrataSidebar.sub("");
      box.textContent = "Open this local app preview on the Alter PC.";
      return;
    }
    if (remote) u = BASE + "/pages/content" + new URL(u).pathname;
    url = u;
    job = id;
    opened = true;
    savePreview(id ? {job: id, url: u} : null);
    const sandbox = remote ? "allow-scripts" : "allow-scripts allow-forms allow-same-origin allow-popups allow-modals";
    box.innerHTML = `<iframe title="App preview" src="${E(u)}" sandbox="${sandbox}" referrerpolicy="no-referrer"></iframe>`;
    prev.el.querySelector(".rt-pv__url").value = u;
    W.StrataSidebar.sub(u);
  }
  // pages Qwen made: what was there when this tab opened is listed, what comes after opens by itself
  let pages = null, shownPage = null, shownAt = 0;
  async function scanPages() {
    if (document.hidden) return;
    let d; try { d = await api("/pages/list"); } catch (e) { return; }
    const first = pages === null, old = new Map((pages || []).map((p) => [p.id, p]));
    const key = JSON.stringify(d.pages), same = !first && key === JSON.stringify(pages); pages = d.pages;
    if (!same) prev.el.querySelector(".rt-pv__pages").innerHTML = pages.length ? `<div class="rt-sb__sec">Made by Qwen</div>` + pages.slice(0, 12).map((p) =>
      `<button type="button" class="rt-sbrow" data-pv-page="${E(p.id)}"><span class="rt-dot${p.id === shownPage ? " rt-dot--on" : ""}"></span><span class="rt-sbrow__main"><b>${E(p.title)}</b><span title="${E(p.path)}">${E(p.path)}</span></span></button>`).join("") : "";
    if (first) return;
    const fresh = pages.find((p) => !old.has(p.id) || p.at > old.get(p.id).at);
    if (fresh) { if (!W.matchMedia("(max-width: 720px)").matches) W.StrataSidebar.show("preview"); return showPage(fresh); }
    const cur = pages.find((p) => p.id === shownPage);
    if (cur && cur.changed > shownAt) showPage(cur);                    // edited: show it again
  }
  function showPage(p) {
    shownPage = p.id; shownAt = p.changed; width = p.device === "phone" ? "phone" : "full";
    prev.el.querySelector(".rt-pv__frame").classList.toggle("rt-pv--phone", width === "phone");
    go(p.url, null, true); W.StrataSidebar.sub(p.title);
    prev.el.querySelectorAll("[data-pv-page]").forEach((b) => b.querySelector(".rt-dot").classList.toggle("rt-dot--on", b.dataset.pvPage === p.id));
  }
  setInterval(scanPages, 1500); scanPages();
  let previewRowsKey = "";
  async function scan() {
    try {
      const d = await api("/agent/previews");
      const active = d.previews.filter((p) => !p.conflict);
      const key = JSON.stringify(d.previews);
      if (key !== previewRowsKey) {
        previewRowsKey = key;
        const box = prev.el.querySelector(".rt-pv__found");
        box.innerHTML = d.previews.length ? `<div class="rt-sb__sec">Local preview jobs</div>` + d.previews.map((p) => {
          const name = (p.project || p.cwd).split(/[\\/]/).filter(Boolean).at(-1) || p.job;
          const title = name + (p.branch ? " · " + p.branch : "");
          const label = `<span class="rt-dot${p.conflict ? "" : " rt-dot--on"}"></span><span class="rt-sbrow__main">
            <b title="${E(p.cwd)}">${E(title)}</b><span title="${E(p.url)}">${E(p.url)} · ${p.conflict ? "port reported by multiple jobs" : E(p.job)}</span></span>`;
          return p.conflict ? `<div class="rt-sbrow">${label}</div>` :
            `<button type="button" class="rt-sbrow" data-pv-job="${E(p.job)}" data-pv-url="${E(p.url)}">${label}</button>`;
        }).join("") : "";
      }
      W.StrataSidebar.badge("preview", active.length);
      if (job && !active.some((p) => p.job === job && p.url === url)) {
        job = url = null;
        savePreview(null);
        prev.el.querySelector(".rt-pv__url").value = "";
        prev.el.querySelector(".rt-pv__frame").innerHTML = `<div class="rt-sb__empty">This job's preview is unavailable. Select an active preview above.</div>`;
        if (W.StrataSidebar.isOpen("preview")) W.StrataSidebar.sub("");
      }
      if (!remote && !opened && active.length) {
        let saved;
        try { saved = JSON.parse(sessionStorage.getItem(previewKey)); } catch (err) {}
        const first = active.find((p) => p.job === saved?.job && p.url === saved.url) || active[0];
        if (!W.matchMedia("(max-width: 720px)").matches) W.StrataSidebar.show("preview");
        go(first.url, first.job);
      }
    } catch (e) {}
  }
  setInterval(scan, 2500);
  scan();
})(window);
