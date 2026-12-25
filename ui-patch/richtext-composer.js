/* richtext-composer.js - the message box, laid out as Claude Code lays it out, and lists that work.

   In the box: a + menu (attach, working folder, Keep going, Auto-approve), the folder's name when one is picked, and the context meter
   next to the save button; no row of controls under the box.
   Typing a list: a line that starts with "- ", "* ", "• " or "1. " is a point. Enter adds the next point, an empty point ends the list,
   Tab and Shift+Tab move points in and out (sub-points), Ctrl+Enter always sends. Outside a list, Enter sends as before.
   Your own messages: lists, **bold**, *italic* and `code` in them are shown as such (safely: the text is escaped first). */
(function (W) {
  const form = document.getElementById("composer"), input = document.getElementById("input");
  if (!form || !input) return;

  const bar = form.querySelector(".st-composer__bar");
  const send = document.getElementById("send-btn"), stop = document.getElementById("stop-btn");
  if (bar && send && stop) {
    const actions = document.createElement("div");
    actions.className = "rt-composer__actions";
    const context = document.createElement("div");
    context.className = "rt-composer__context";
    const codeStop = stop.cloneNode(true);
    codeStop.id = "rt-code-composer-stop";
    const sessionStop = document.querySelector(".rt-code [data-code-stop]");
    codeStop.addEventListener("click", () => sessionStop?.click());
    actions.append(context, send, stop, codeStop);
    bar.append(actions);

    const arrangeActions = () => {
      const code = W.StrataCode?.mode() === "code";
      const stopping = code ? !!sessionStop && !sessionStop.hidden : !stop.hidden;
      const focused = document.activeElement;
      actions.dataset.mode = code ? "code" : "chat";
      actions.dataset.stopping = String(stopping);
      codeStop.hidden = !code || !stopping;
      if (stopping && actions.firstElementChild !== send) context.before(send);
      if (!stopping && context.nextElementSibling !== send) context.after(send);
      if (focused === send && document.activeElement !== send && !send.disabled && send.getClientRects().length) send.focus({preventScroll: true});
    };
    const observer = new MutationObserver(arrangeActions);
    observer.observe(stop, {attributeFilter: ["hidden"]});
    observer.observe(send, {attributeFilter: ["disabled"]});
    if (sessionStop) observer.observe(sessionStop, {attributeFilter: ["hidden"]});
    W.addEventListener("strata:mode", arrangeActions);
    arrangeActions();
  }

  // Attach, the working folder, Keep going and Auto-approve share the + menu.
  // Their own scripts keep drawing and saving them.
  const plus = document.createElement("button"); plus.type = "button"; plus.className = "rt-plus";
  plus.setAttribute("aria-haspopup", "menu"); plus.setAttribute("aria-expanded", "false"); plus.setAttribute("aria-label", "More: attach, folder, Keep going, Auto-approve");
  plus.title = "Attach, working folder, Keep going, Auto-approve";
  plus.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v10M3 8h10" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none"/></svg><span>Attach</span><span class="rt-plus__dot" hidden></span>`;
  const menu = document.createElement("div"); menu.className = "rt-plusmenu"; menu.setAttribute("role", "menu"); menu.hidden = true;
  menu.innerHTML = `<button type="button" class="rt-plusmenu__item" role="menuitem" data-pm="attach"><span class="rt-plusmenu__ico">📎</span><span>Attach a file or picture</span></button>
    <button type="button" class="rt-plusmenu__item" role="menuitem" data-pm="folder"><span class="rt-plusmenu__ico">📁</span><span class="rt-plusmenu__folder">Working folder</span></button>
    <div class="rt-plusmenu__sep" role="separator"></div><div class="rt-plusmenu__sw"></div>
    <div class="rt-plusmenu__tip">Shift+Enter: new line · start a line with - or 1. for a list</div>`;
  const hint = document.createElement("span"); hint.className = "rt-cbar__hint";     // kept for the list tips, shown in the menu's footer
  const folderChip = document.createElement("button"); folderChip.type = "button"; folderChip.className = "rt-chip rt-barfolder"; folderChip.hidden = true;
  if (bar) {
    bar.prepend(plus);
    bar.append(menu);
    bar.insertBefore(hint, bar.querySelector(".rt-composer__actions"));
  }
  const mode = bar && bar.querySelector(".rt-mode"); if (mode) mode.after(folderChip);
  const swBox = menu.querySelector(".rt-plusmenu__sw");
  function gather() {                                   // the scripts add their controls next to the box, at their own pace
    const host = form.parentNode;
    const wf = host.querySelector(":scope > .rt-wf, :scope > .rt-cbar .rt-wf"); if (wf) form.append(wf);           // the folder picker, anchored to the box
    const goal = host.querySelector(":scope > .rt-goal:not(.rt-auto)"); if (goal) swBox.append(goal);
    const auto = host.querySelector(":scope > .rt-auto"); if (auto) swBox.append(auto);
    paint();
  }
  function paint() {                                    // the folder's name, and a warning dot while Auto-approve is on
    const f = W.AlterFolder && W.AlterFolder();
    menu.querySelector(".rt-plusmenu__folder").textContent = f && f.path ? `Working folder: ${f.name}` : "Working folder: none";
    folderChip.hidden = !(f && f.path); folderChip.textContent = f && f.path ? "📁 " + f.name : ""; folderChip.title = f && f.path ? `Chat works in ${f.path}. Click to change.` : "";
    const auto = document.querySelector(".rt-auto");
    const on = !!auto && auto.getAttribute("aria-checked") === "true";
    plus.querySelector(".rt-plus__dot").hidden = !on;
    plus.classList.toggle("rt-plus--auto", on);
    const mp = document.querySelector(".rt-m__plus"); if (mp) mp.classList.toggle("rt-plus--auto", on);           // the phone's + too
    plus.title = on ? "Auto-approve is ON: every card is answered yes by itself. Click to change." : "Attach, working folder, Keep going, Auto-approve";
  }
  const openFolder = () => { const b = document.querySelector(".rt-wf__btn"); if (b) b.click(); };
  function show(on) { menu.hidden = !on; plus.setAttribute("aria-expanded", String(on)); if (on) { paint(); const first = menu.querySelector("button"); if (first) first.focus(); } }
  plus.addEventListener("click", (e) => { e.stopPropagation(); show(menu.hidden); });
  folderChip.addEventListener("click", (e) => { e.stopPropagation(); openFolder(); });
  menu.addEventListener("click", (e) => {
    const it = e.target.closest("[data-pm]"); if (!it) return;
    e.stopPropagation(); show(false);
    if (it.dataset.pm === "attach") { const a = document.getElementById("attach-btn"); if (a) a.click(); }
    if (it.dataset.pm === "folder") setTimeout(openFolder, 0);
  });
  document.addEventListener("click", (e) => { if (!menu.hidden && !menu.contains(e.target) && e.target !== plus) show(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { show(false); plus.focus(); } });
  gather(); new MutationObserver(gather).observe(form.parentNode, {childList: true});
  setInterval(paint, 1500);

  // the phone: the same items in its own + sheet (richtext-mobile.js), which lists the bar's buttons
  function phoneItems() {
    const sheet = document.querySelector(".rt-msheet"), box = sheet && sheet.querySelector(".rt-msheet__items");
    if (!sheet || sheet.hidden || sheet.dataset.kind !== "plus" || !box || box.querySelector("[data-rt-pm]")) return;
    box.querySelectorAll(".rt-msheet__item").forEach((b) => { if (/More: attach, folder/.test(b.textContent)) b.remove(); });
    const f = W.AlterFolder && W.AlterFolder();
    const sw = (sel, label) => { const t = document.querySelector(sel); return t ? `<button type="button" class="rt-msheet__item" data-rt-pm="${sel}"><span class="rt-msheet__ico">${t.getAttribute("aria-checked") === "true" ? "●" : "○"}</span><span>${label}: ${t.getAttribute("aria-checked") === "true" ? "on" : "off"}</span></button>` : ""; };
    box.insertAdjacentHTML("beforeend", `<button type="button" class="rt-msheet__item" data-rt-pm="folder"><span class="rt-msheet__ico">📁</span><span>Working folder: ${f && f.path ? f.name.replace(/[<&>"]/g, "") : "none"}</span></button>` +
      sw(".rt-goal:not(.rt-auto)", "Keep going") + sw(".rt-auto", "Auto-approve"));
    box.querySelectorAll("[data-rt-pm]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation(); sheet.hidden = true;
      if (b.dataset.rtPm === "folder") setTimeout(openFolder, 0); else { const t = document.querySelector(b.dataset.rtPm); if (t) t.click(); }
    }));
  }
  new MutationObserver(phoneItems).observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"]});

  // ------------------------------------------------------------------ lists while typing
  const ITEM = /^([ \t]*)([-*•]|(\d+)([.)]))[ \t]+(.*)$/;
  const EMPTY = /^([ \t]*)([-*•]|\d+[.)])[ \t]*$/;
  function lineAt(v, pos) { const s = v.lastIndexOf("\n", pos - 1) + 1; let e = v.indexOf("\n", pos); if (e < 0) e = v.length; return {s, e, text: v.slice(s, e)}; }
  function put(text, from, to, caret) {               // through execCommand where it works, so Ctrl+Z undoes it
    input.focus(); input.setSelectionRange(from, to);
    if (!document.execCommand || !document.execCommand("insertText", false, text)) input.setRangeText(text, from, to, "end");
    if (caret !== undefined) input.setSelectionRange(caret, caret);
    input.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function inList() { const l = lineAt(input.value, input.selectionStart); return ITEM.test(l.text) || EMPTY.test(l.text); }
  function showHint() {
    const on = document.activeElement === input;
    hint.textContent = !on ? "" : inList() ? "Enter: next point · Tab: sub-point · Ctrl+Enter: send" : "";
    input.title = hint.textContent;
  }

  document.addEventListener("keydown", (e) => {       // before Strata's own Enter, which sends
    if (e.target !== input || e.isComposing || e.keyCode === 229) return;
    const v = input.value, a = input.selectionStart, z = input.selectionEnd;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {                          // always send
      e.preventDefault(); e.stopImmediatePropagation(); form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", {cancelable: true})); return;
    }
    const l = lineAt(v, a);
    if (e.key === "Enter" && !e.altKey && a === z) {
      const empty = EMPTY.exec(l.text);
      if (empty && a === l.e) {                                                       // an empty point ends the list
        e.preventDefault(); e.stopImmediatePropagation();
        const ind = empty[1];
        if (ind) put(ind.slice(0, Math.max(0, ind.length - 2)) + l.text.slice(ind.length), l.s, l.e);   // a sub-point steps out one level first
        else if (l.s > 0) put("\n", l.s - 1, l.e);                                   // the line stays, empty, for what comes after the list
        else put("", l.s, l.e);
        return;
      }
      const m = ITEM.exec(l.text);
      if (m && a > l.s + m[1].length + m[2].length) {                               // the next point, numbered on
        e.preventDefault(); e.stopImmediatePropagation();
        const mark = m[3] ? (parseInt(m[3], 10) + 1) + m[4] : m[2];
        put("\n" + m[1] + mark + " ", a, a);
        return;
      }
    }
    if (e.key === "Tab" && !e.ctrlKey && !e.altKey && !e.metaKey) {
      const first = lineAt(v, a).s, last = lineAt(v, z).e;
      const lines = v.slice(first, last).split("\n");
      if (!lines.every((x) => ITEM.test(x) || EMPTY.test(x) || !x.trim())) return;  // only inside a list; elsewhere Tab moves on
      e.preventDefault(); e.stopImmediatePropagation();
      const moved = lines.map((x) => !x.trim() ? x : e.shiftKey ? x.replace(/^( {1,2}|\t)/, "") : "  " + x);
      const shift = moved[0].length - lines[0].length;
      put(moved.join("\n"), first, last);
      if (a === z) input.setSelectionRange(Math.max(first, a + shift), Math.max(first, a + shift));
      showHint();
    }
  }, true);
  ["keyup", "click", "focus", "blur", "input"].forEach((t) => input.addEventListener(t, showHint));

  // ------------------------------------------------------------------ your own messages: lists and light formatting
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const inline = (s) => esc(s).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>").replace(/(^|[\s(])\*([^\s*][^*\n]*?[^\s*]|[^\s*])\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
  const width = (ind) => ind.replace(/\t/g, "    ").length;
  W.AlterUserText = function (text) {
    const lines = String(text).split("\n");
    if (!lines.some((x) => ITEM.test(x)) && !/`[^`\n]+`|\*\*[^*\n]+\*\*/.test(text)) return null;      // plain text stays as it is
    let html = "", para = [];
    const stack = [];                                   // open lists: {w: indent, tag}
    const flush = () => { if (para.length) { html += "<p>" + para.map(inline).join("<br>") + "</p>"; para = []; } };
    const close = (w) => { while (stack.length && stack[stack.length - 1].w > w) html += "</li></" + stack.pop().tag + ">"; };
    for (const x of lines) {
      const m = ITEM.exec(x);
      if (!m) {
        if (!x.trim()) { close(-1); flush(); continue; }
        if (stack.length && /^[ \t]+\S/.test(x)) { html += "<br>" + inline(x.trim()); continue; }       // a point that goes on over two lines
        close(-1); para.push(x); continue;
      }
      flush();
      const w = width(m[1]), tag = m[3] ? "ol" : "ul";
      close(w);
      const top = stack[stack.length - 1];
      if (!top || w > top.w) { stack.push({w, tag}); html += `<${tag}` + (m[3] && m[3] !== "1" ? ` start="${parseInt(m[3], 10)}"` : "") + "><li>"; }
      else if (top.tag !== tag) { html += "</li></" + stack.pop().tag + `><${tag}><li>`; stack.push({w, tag}); }
      else html += "</li><li>";
      html += inline(m[5]);
    }
    close(-1); flush();
    return html;
  };
  function dress() {
    for (const b of document.querySelectorAll(".st-msg--user > .st-bubble:not([data-rt-ut])")) {
      b.setAttribute("data-rt-ut", "");
      const html = W.AlterUserText(b.textContent);
      if (html !== null) { b.innerHTML = html; b.classList.add("rt-ut"); }
    }
  }
  let soon = 0;
  new MutationObserver(() => { if (!soon) soon = requestAnimationFrame(() => { soon = 0; dress(); }); }).observe(document.body, {childList: true, subtree: true});
  dress();

  // ------------------------------------------------------------------ when a reply ends: its end in view (as ChatGPT and Claude do)
  // Unless the person scrolled up in the last few seconds to read something; then the page stays where they are.
  let touched = 0;
  ["wheel", "touchmove", "keydown"].forEach((t) => document.addEventListener(t, (e) => { if (t !== "keydown" || /^(PageUp|PageDown|ArrowUp|ArrowDown|Home|End)$/.test(e.key)) touched = Date.now(); }, {passive: true}));
  function scroller() {
    const code = W.StrataCode && W.StrataCode.mode && W.StrataCode.mode() === "code";
    let e = code ? document.querySelector(".rt-code__log") : null;
    for (; e && e !== document.body; e = e.parentElement) { const o = getComputedStyle(e).overflowY; if ((o === "auto" || o === "scroll") && e.scrollHeight > e.clientHeight) return e; }
    return document.getElementById("chat-scroll");
  }
  const working = () => { try { return (typeof busy !== "undefined" && !!busy) || !!(W.StrataCode && W.StrataCode.running && W.StrataCode.running()); } catch (e) { return false; } };
  let was = false;
  setInterval(() => {
    const now = working();
    if (was && !now && Date.now() - touched > 4000) setTimeout(() => { const s = scroller(); if (s) s.scrollTo({top: s.scrollHeight, behavior: "smooth"}); }, 350);
    was = now;
  }, 400);
})(window);
