/* richtext-folder.js - the folder Chat works in, picked next to the message box (as Claude Code works in its project folder).
   The host keeps it (one for every chat and device); this script shows the button and the picker, and gives richtext-live.js the
   lines about the folder and its notes file for the chat's instructions. */
(function (W) {
  if (!W.StrataHostBase) return;
  const spot = document.querySelector("#composer") || document.querySelector(".st-composer");
  if (!spot) return;
  let now = {path: null, recent: []};
  const NOTES_INTRO = " The folder's notes file {file}, written by the user for work in this folder; follow it:\n<<<\n{text}\n>>>";
  W.AlterFolder = () => now;
  W.AlterFolderNote = function () {
    if (!now.path) return "";
    return ` Working folder, picked by the user: ${now.path}. Work there unless the user names another place: the terminal starts in it, ` +
      "find_files searches only it unless you give a folder (give Downloads, Documents and so on for other places), a relative path in change_files or show_page means a path inside it, " +
      "and new files for this work go in it. Say so before you change anything outside it." +
      (now.notes ? NOTES_INTRO.replace("{file}", now.notes_file).replace("{text}", now.notes) : "");
  };

  async function call(path, body) {
    const r = await fetch(W.StrataHostBase + "/workfolder" + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`); return d;
  }
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };

  const wrap = el("span", "rt-wf");
  const b = el("button", "rt-chip rt-wf__btn"); b.type = "button"; b.setAttribute("aria-haspopup", "dialog"); b.setAttribute("aria-expanded", "false");
  const pop = el("div", "rt-wf__pop"); pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", "Working folder"); pop.hidden = true;
  wrap.append(b, pop);
  const draw = () => {
    b.innerHTML = '<svg class="rt-chip__ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 4.5a1 1 0 0 1 1-1h3.6l1.4 1.5h6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';
    b.append(now.path ? now.name : "No folder");
    b.title = now.path ? `Chat works in ${now.path}` + (now.notes_file ? ` and follows its ${now.notes_file}` : "") + ". Click to change." : "Pick the folder Chat works in: the terminal starts there, and files and pages are found and made there.";
    b.setAttribute("aria-pressed", String(!!now.path));
  };
  async function load() { try { now = await call("/state"); } catch (e) { /* the host is restarting */ } draw(); }

  // ---- the picker
  let at = null;                                    // the folder being looked at in the picker
  async function render(path) {
    pop.textContent = "";
    const head = el("div", "rt-wf__head");
    head.append(el("strong", "", "Working folder"), el("span", "rt-wf__cur", now.path || "none"));
    const form = el("form", "rt-wf__type");
    const input = el("input"); input.type = "text"; input.placeholder = "Paste a folder path, e.g. D:\\Projects\\bakery"; input.setAttribute("aria-label", "Folder path"); input.spellcheck = false;
    const go = el("button", "rt-mini", "Use"); go.type = "submit";
    form.append(input, go);
    form.addEventListener("submit", ev => { ev.preventDefault(); if (input.value.trim()) use(input.value.trim()); });
    pop.append(head, form);
    if (now.recent && now.recent.length) {
      pop.append(el("div", "rt-wf__label", "Recent"));
      const ul = el("div", "rt-wf__list");
      now.recent.forEach(r => { const x = el("button", "rt-wf__item", r); x.type = "button"; x.addEventListener("click", () => use(r)); ul.append(x); });
      pop.append(ul);
    }
    pop.append(el("div", "rt-wf__label", "Browse"));
    const nav = el("div", "rt-wf__nav"); pop.append(nav);
    let d;
    try { d = await call("/list?path=" + encodeURIComponent(path || "")); } catch (e) { nav.append(el("div", "rt-wf__err", e.message)); d = null; }
    if (d) {
      at = d.path;
      const bar = el("div", "rt-wf__bar");
      if (d.path !== null) {
        const up = el("button", "rt-mini", "↑ Up"); up.type = "button"; up.addEventListener("click", () => render(d.parent || "")); bar.append(up);
        bar.append(el("span", "rt-wf__at", d.path));
        if (d.can_use) { const u = el("button", "rt-mini rt-wf__use", "Use this folder"); u.type = "button"; u.addEventListener("click", () => use(d.path)); bar.append(u); }
      } else bar.append(el("span", "rt-wf__at", "This PC"));
      nav.append(bar);
      const list = el("div", "rt-wf__list rt-wf__list--scroll");
      d.folders.forEach(f => { const x = el("button", "rt-wf__item", "📁 " + f.name); x.type = "button"; x.addEventListener("click", () => render(f.path)); list.append(x); });
      if (!d.folders.length) list.append(el("div", "rt-wf__empty", "No folders inside."));
      if (d.more) list.append(el("div", "rt-wf__empty", `and ${d.more} more`));
      nav.append(list);
    }
    const foot = el("div", "rt-wf__foot");
    if (now.path) { const c = el("button", "rt-mini", "Clear folder"); c.type = "button"; c.addEventListener("click", () => use(null)); foot.append(c); }
    const close = el("button", "rt-mini", "Close"); close.type = "button"; close.addEventListener("click", hide); foot.append(close);
    pop.append(foot);
  }
  async function use(path) {
    try { now = await call("/set", {path}); hide(); if (typeof toast === "function") toast("ok", "Working folder", now.path ? `Chat now works in ${now.path}` + (now.notes_file ? `, following its ${now.notes_file}` : "") : "No working folder"); }
    catch (e) { if (typeof toast === "function") toast("warn", "Working folder", e.message); else W.alert(e.message); }
    draw();
  }
  function show() { pop.hidden = false; b.setAttribute("aria-expanded", "true"); render(now.path || at || ""); }
  function hide() { pop.hidden = true; b.setAttribute("aria-expanded", "false"); }
  b.addEventListener("click", () => (pop.hidden ? show() : hide()));
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !pop.hidden) { hide(); b.focus(); } });
  document.addEventListener("click", e => { if (!pop.hidden && !wrap.contains(e.target)) hide(); });

  draw(); (document.querySelector(".rt-auto") || document.querySelector(".rt-goal") || spot).insertAdjacentElement("afterend", wrap);
  load(); document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
})(window);
