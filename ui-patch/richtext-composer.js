/* richtext-composer.js - the message box, laid out as Claude Code lays it out, and lists that work.

   Below the box: one quiet row, the working folder on the left and the Keep going and Auto-approve switches on the right (their own scripts
   keep drawing and saving them; this only moves them into the row).
   Typing a list: a line that starts with "- ", "* ", "• " or "1. " is a point. Enter adds the next point, an empty point ends the list,
   Tab and Shift+Tab move points in and out (sub-points), Ctrl+Enter always sends. Outside a list, Enter sends as before.
   Your own messages: lists, **bold**, *italic* and `code` in them are shown as such (safely: the text is escaped first). */
(function (W) {
  const form = document.getElementById("composer"), input = document.getElementById("input");
  if (!form || !input) return;

  // ------------------------------------------------------------------ the row below the box
  const row = document.createElement("div"); row.className = "rt-cbar";
  const left = document.createElement("div"); left.className = "rt-cbar__side";
  const right = document.createElement("div"); right.className = "rt-cbar__side rt-cbar__side--end";
  const hint = document.createElement("span"); hint.className = "rt-cbar__hint"; hint.setAttribute("aria-live", "polite");
  row.append(left, hint, right);
  form.insertAdjacentElement("afterend", row);
  function gather() {                                   // the scripts add their controls next to the box, at their own pace
    const wf = form.parentNode.querySelector(":scope > .rt-wf"); if (wf) left.append(wf);
    const goal = form.parentNode.querySelector(":scope > .rt-goal:not(.rt-auto)"); if (goal) right.append(goal);
    const auto = form.parentNode.querySelector(":scope > .rt-auto"); if (auto) right.append(auto);
  }
  gather(); new MutationObserver(gather).observe(form.parentNode, {childList: true});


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
    hint.textContent = !on ? "" : inList() ? "Enter: next point · Tab: sub-point · Ctrl+Enter: send" : "Shift+Enter: new line · start a line with - or 1. for a list";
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
})(window);
