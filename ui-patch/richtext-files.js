// richtext-files.js - M7: the Files and Preview panels of the right sidebar (local add-on).
// Files: a read-only view of the open project - folders, a name filter, the file with line numbers and colours. Step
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
  let cwd = ".", openPath = null;
  const files = W.StrataSidebar.register({id: "files", icon: "▦", title: "Files", mount(el) {
    el.innerHTML = `<div class="rt-files__bar"><input class="st-input rt-files__filter" placeholder="Filter this folder" spellcheck="false"></div>
      <div class="rt-files__crumbs"></div><div class="rt-files__list"></div><div class="rt-files__view"></div>`;
    el.querySelector(".rt-files__filter").addEventListener("input", (e) => {
      const q = e.target.value.toLowerCase();
      for (const b of el.querySelectorAll(".rt-files__list [data-name]")) b.hidden = q && !b.dataset.name.toLowerCase().includes(q);
    });
    el.addEventListener("click", (e) => {
      const d = e.target.closest("[data-dir]"); if (d) return listDir(d.dataset.dir);
      const f = e.target.closest("[data-file]"); if (f) return openFile(f.dataset.file);
    });
  }, show: () => { if (!openPath) listDir(cwd); }});
  async function listDir(path) {
    const p = proj(), el = files.el;
    if (!p) { el.querySelector(".rt-files__list").innerHTML = `<div class="rt-sb__empty">Open a project in Code mode to browse its files.</div>`; return; }
    try {
      const d = await api(`/agent/tree?project=${encodeURIComponent(p.root)}&path=${encodeURIComponent(path)}`);
      cwd = d.path;
      const parts = d.path === "." ? [] : d.path.split("/");
      el.querySelector(".rt-files__crumbs").innerHTML = `<button type="button" data-dir=".">${E(p.name)}</button>` +
        parts.map((x, i) => ` / <button type="button" data-dir="${E(parts.slice(0, i + 1).join("/"))}">${E(x)}</button>`).join("");
      const up = d.path === "." ? "" : `<button type="button" class="rt-files__item" data-dir="${E(parts.slice(0, -1).join("/") || ".")}" data-name="..">⬆ ..</button>`;
      el.querySelector(".rt-files__list").innerHTML = up +
        d.dirs.map((n) => `<button type="button" class="rt-files__item" data-dir="${E((d.path === "." ? "" : d.path + "/") + n)}" data-name="${E(n)}">📁 ${E(n)}</button>`).join("") +
        d.files.map((f) => `<button type="button" class="rt-files__item" data-file="${E((d.path === "." ? "" : d.path + "/") + f.name)}" data-name="${E(f.name)}">📄 ${E(f.name)}<span>${f.size < 1024 ? f.size + " B" : Math.round(f.size / 1024) + " KB"}</span></button>`).join("");
      el.querySelector(".rt-files__list").hidden = false;
      el.querySelector(".rt-files__view").innerHTML = ""; openPath = null;
      W.StrataSidebar.sub(d.path === "." ? p.root : d.path);
    } catch (e) { el.querySelector(".rt-files__list").innerHTML = `<div class="rt-sb__empty">${E(e.message)}</div>`; }
  }
  async function openFile(path, line) {
    const p = proj(), el = files.el;
    if (!p) return;
    if (!W.StrataSidebar.isOpen("files")) W.StrataSidebar.show("files");
    try {
      const d = await api(`/agent/file?project=${encodeURIComponent(p.root)}&path=${encodeURIComponent(path)}`);
      openPath = d.path;
      const ext = (d.path.split(".").pop() || "").toLowerCase(), lang = LANG[ext];
      let html = E(d.text);
      if (W.hljs && d.text.length < 300000) {
        try { html = lang && W.hljs.getLanguage(lang) ? W.hljs.highlight(d.text, {language: lang, ignoreIllegals: true}).value : html; } catch (e) {}
      }
      const lines = html.split("\n");
      const dir = d.path.includes("/") ? d.path.slice(0, d.path.lastIndexOf("/")) : ".";
      el.querySelector(".rt-files__list").hidden = true;
      el.querySelector(".rt-files__crumbs").innerHTML = `<button type="button" data-dir="${E(dir)}">⬅ ${E(dir === "." ? p.name : dir)}</button> / <b>${E(d.path.split("/").pop())}</b>`;
      el.querySelector(".rt-files__view").innerHTML = `<div class="rt-files__meta">${E(d.path)} · ${lines.length} lines${d.cut ? " · only the first 400 KB" : ""} · read-only</div>
        <pre class="rt-files__code hljs">${lines.map((l, i) => `<span class="rt-files__ln${line && i + 1 === line ? " rt-files__ln--hit" : ""}" data-line="${i + 1}"><i>${i + 1}</i>${l || " "}</span>`).join("\n")}</pre>`;
      W.StrataSidebar.sub(d.path);
      if (line) el.querySelector(`[data-line="${line}"]`)?.scrollIntoView({block: "center"});
    } catch (e) { if (typeof toast === "function") toast("warn", "Could not open the file", e.message); }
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
  W.StrataFiles = {openFile};

  // ================================================================== Preview
  let url = null, job = null, opened = false, width = "full";
  const previewKey = "strata.preview.job";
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
  W.StrataPreview = {open(id, address) { W.StrataSidebar.show("preview"); go(address, id); }};
  function go(u, id = null) {
    if (!u) return;
    if (!/^https?:/i.test(u)) u = "http://" + u;
    if (!LOCAL.test(u)) { if (typeof toast === "function") toast("warn", "Local addresses only", "The preview shows apps running on this PC (localhost or 127.0.0.1)."); return; }
    url = u;
    job = id;
    opened = true;
    savePreview(id ? {job: id, url: u} : null);
    const box = prev.el.querySelector(".rt-pv__frame");
    box.innerHTML = `<iframe title="App preview" src="${E(u)}" sandbox="allow-scripts allow-forms allow-same-origin allow-popups allow-modals" referrerpolicy="no-referrer"></iframe>`;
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
    if (cur && url === cur.url && cur.changed > shownAt) showPage(cur);                    // edited: show it again
  }
  function showPage(p) {
    shownPage = p.id; shownAt = p.changed; width = p.device === "phone" ? "phone" : "full";
    prev.el.querySelector(".rt-pv__frame").classList.toggle("rt-pv--phone", width === "phone");
    go(p.url); W.StrataSidebar.sub(p.title);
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
      if (!opened && active.length) {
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
