// richtext.js - a local add-on for Strata's chat page (not part of Strata; <Alter>\ui-patch, re-applied after updates).
// It replaces app.js's markdown() with a fuller one: heading levels, nested and numbered lists, task lists, aligned tables
// with copy buttons, strikethrough, underscore emphasis, bare links, merged quotes and callouts. Like the original it
// escapes everything first and only then adds its own tags, and it reuses app.js's codeBlock() for fenced code.
"use strict";
// Where the page reaches the terminal / Code mode host: directly on this PC, or through the Alter Remote gateway (/th).
window.StrataHostBase = window.StrataHostBase || ((location.port === "8080" && /^(127\.0\.0\.1|localhost)$/.test(location.hostname))
  ? "http://127.0.0.1:8092" : location.origin + "/th");
// Alter: the page is Strata's chat with Alter's additions; the header and the tab say Alter (Strata stays the engine)
(function () {
  const brand = () => { const b = document.querySelector(".st-header__brand"); if (b && !b.dataset.alter) {
    for (const n of b.childNodes) if (n.nodeType === 3 && /Strata/.test(n.textContent)) n.textContent = n.textContent.replace("Strata", "Alter");
    const a = b.querySelector("a, span"); if (a && a.textContent.trim() === "Strata") a.textContent = "Alter";
    b.dataset.alter = "1"; b.title = "Alter - running on Strata"; } };
  const title = () => { if (/Strata/.test(document.title)) document.title = document.title.replace(/Strata/g, "Alter"); };
  brand(); title();
  document.addEventListener("DOMContentLoaded", () => { brand(); title(); });
  new MutationObserver(title).observe(document.querySelector("title") || document.head, {childList: true, subtree: true, characterData: true});
})();
(function (root) {
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const indentOf = (l) => l.match(/^ */)[0].length;
  const LI = /^( *)([-*+]|\d{1,9}[.)])[ \t]+(.*)$/;
  const isDelim = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l) && l.includes("-") && (l.includes("|") || /:?-{2,}:?/.test(l));

  // ---------------------------------------------------------------- inline
  function inline(s) {
    const keep = [];
    const hold = (html) => { keep.push(html); return `\u0000${keep.length - 1}\u0000`; };
    s = s.replace(/(`+)([^`\n]|[^`\n][\s\S]*?[^`\n])\1(?!`)/g, (_, t, c) => hold(`<code class="inline">${E(c.trim() || c)}</code>`));
    s = s.replace(/\\([\\`*_{}\[\]()#+\-.!|~>])/g, (_, c) => hold(E(c)));
    s = s.replace(/\[\^([^\]\s]+)\]/g, (all, id) => {                                    // footnote reference [^id]
      const n = FN && FN.num(id);
      return n ? hold(`<sup class="rt-fnref"><button type="button" data-rt-fn="${n}" aria-label="Footnote ${n}">${n}</button></sup>`) : all;
    });                 // \* \_ \| ... stay literal
    // Angle-bracket targets and balanced parentheses keep URLs such as standards pages intact.
    s = s.replace(/!?\[([^\]\n]+)\]\((?:<(https?:\/\/[^\s<>\u0000]+)>|(https?:\/\/(?:[^\s()<>\u0000]|\([^\s()<>\u0000]*\))+))\)/g,
      (_, title, bracketed, url) => hold(`<a href="${E(bracketed || url)}" target="_blank" rel="noopener noreferrer">${E(title)}</a>`));
    s = s.replace(/<(https?:\/\/[^>\s]+)>/g, (_, u) => hold(`<a href="${E(u)}" target="_blank" rel="noopener noreferrer">${E(u)}</a>`));
    s = s.replace(/\bhttps?:\/\/[^\s<>"'`]+/g, (u) => {
      const m = u.match(/^(.*?)([.,;:!?)\]]*)$/);                                          // a sentence's full stop is not part of the link
      let url = m[1], tail = m[2];
      if (tail.startsWith(")") && url.includes("(")) { url += ")"; tail = tail.slice(1); }
      return hold(`<a href="${E(url)}" target="_blank" rel="noopener noreferrer">${E(url)}</a>`) + tail;
    });
    s = E(s)
      .replace(/\*\*\*(?=\S)([^*\n]*?\S)\*\*\*/g, "<strong><em>$1</em></strong>")
      .replace(/\*\*(?=\S)([^\n]*?\S)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^\w])__(?=\S)([^\n]*?\S)__(?!\w)/g, "$1<strong>$2</strong>")
      .replace(/(^|[^*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![*\w])/g, "$1<em>$2</em>")
      .replace(/(^|[^\w])_(?=[^\s_])([^_\n]*?[^\s_])_(?!\w)/g, "$1<em>$2</em>")
      .replace(/~~(?=\S)([^~\n]*?\S)~~/g, "<del>$1</del>")
      .replace(/==(?=\S)([^=\n]*?\S)==/g, "<mark>$1</mark>")
      .replace(/(^|[\s(\[:;,])([+\-−]\s?[$€£₹¥]?\d[\d,]*(?:\.\d+)?\s?(?:%|pts|bps|pp))(?![\w])/g,
               (all, pre, n) => `${pre}<span class="${/^[-−]/.test(n) ? "rt-down" : "rt-up"}">${n}</span>`)
      .replace(/([▲↑])/g, '<span class="rt-up">$1</span>').replace(/([▼↓])/g, '<span class="rt-down">$1</span>');
    for (let k = 0; k < 3 && s.includes("\u0000"); k++) s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => keep[+i]);
    return s;
  }

  // ---------------------------------------------------------------- tables
  function cells(row) {
    const out = []; let cur = "", tick = 0;
    for (let i = 0; i < row.length; i++) {
      const c = row[i];
      if (c === "\\" && row[i + 1] === "|") { cur += "|"; i++; continue; }
      if (c === "`") { let n = 1; while (row[i + n] === "`") n++; tick = tick === n ? 0 : tick || n; cur += row.slice(i, i + n); i += n - 1; continue; }
      if (c === "|" && !tick) { out.push(cur); cur = ""; continue; }
      cur += c;
    }
    out.push(cur);
    const t = row.trim();
    if (t.startsWith("|")) out.shift();
    if (t.endsWith("|") && !t.endsWith("\\|") && out.length) out.pop();
    return out.map((x) => x.trim());
  }
  const NUM = /^[-+−]?[$€£₹¥]?\s?\d[\d,.\s]*(%|[kKmMbBxX×]|\s?(ms|s|GB|MB|KB|GiB|MiB|tok\/s|°C|W))?$/;
  function table(head, delim, rows) {
    const h = cells(head), n = h.length;
    const al = cells(delim).map((d) => (/^:-+:$/.test(d) ? "center" : /-+:$/.test(d) ? "right" : /^:-+/.test(d) ? "left" : ""));
    const body = rows.map((r) => { const c = cells(r); while (c.length < n) c.push(""); return c.slice(0, n); });
    for (let j = 0; j < n; j++) {                                                     // unaligned columns of numbers sit right
      if (al[j]) continue;
      const vals = body.map((r) => r[j]).filter((v) => v && v !== "-" && v !== "–");
      if (vals.length && vals.every((v) => NUM.test(v.replace(/\*\*/g, "")))) al[j] = "right num";
    }
    const SIGNED = /^\s*(\*\*)?[+\-−]\s?[$€£₹¥]?\d[\d,]*(\.\d+)?\s?(%|pts|bps|pp)?(\*\*)?\s*$/;
    const sign = (v) => (SIGNED.test(v) ? (/^\s*(\*\*)?[-−]/.test(v) ? " rt-down" : " rt-up") : "");
    const cls = (j, v = "") => (al[j] || sign(v) ? ` class="${al[j] ? "rt-" + al[j].split(" ").join(" rt-") : ""}${sign(v)}"` : "");
    let html = `<div class="rt-table"><div class="rt-table__scroll"><table><thead><tr>${h.map((c, j) => `<th${cls(j)}>${inline(c)}</th>`).join("")}</tr></thead><tbody>`;
    html += body.map((r) => `<tr>${r.map((c, j) => `<td${cls(j, c)}>${inline(c)}</td>`).join("")}</tr>`).join("");
    html += `</tbody></table></div><div class="rt-table__bar"><button class="rt-mini" data-rt-copy="md" type="button">Copy table</button>` +
            `<button class="rt-mini" data-rt-copy="csv" type="button">Copy CSV</button></div></div>`;
    return html;
  }

  // ---------------------------------------------------------------- lists
  function list(lines) {
    const out = [];
    let cur = null;
    const base = indentOf(lines[0]);
    for (const l of lines) {
      const m = l.match(LI);
      if (m && m[1].length <= base + 1) {
        const ordered = /\d/.test(m[2]);
        if (!cur || cur.ordered !== ordered) {
          cur = {ordered, start: ordered ? parseInt(m[2], 10) : 1, items: []};
          out.push(cur);
        }
        cur.items.push({first: m[3], rest: [], pad: m[1].length + m[2].length + 1, num: ordered ? parseInt(m[2], 10) : 0});
      } else if (cur) {
        const it = cur.items[cur.items.length - 1];
        it.rest.push(l.slice(Math.min(indentOf(l), it.pad)));
      }
    }
    return out.map((L) => {
      const tag = L.ordered ? "ol" : "ul";
      const start = L.ordered && L.start !== 1 ? ` start="${L.start}"` : "";
      const task = L.items.some((it) => /^\[[ xX]\]\s/.test(it.first));
      let expect = L.start;
      const lis = L.items.map((it) => {
        const val = L.ordered && it.num !== expect ? ` value="${it.num}"` : "";   // a jump in the numbers is kept
        if (L.ordered) expect = it.num + 1;
        let first = it.first, pre = "", cls = "";
        const t = first.match(/^\[([ xX])\]\s+(.*)$/);
        if (t) { pre = `<input type="checkbox" disabled${t[1] !== " " ? " checked" : ""}> `; first = t[2]; cls = ' class="rt-task"'; }
        while (it.rest.length && !it.rest[it.rest.length - 1].trim()) it.rest.pop();
        const inner = it.rest.length ? markdown(it.rest.join("\n")) : "";
        return `<li${cls}${val}>${pre}${inline(first)}${inner}</li>`;
      }).join("");
      return `<${tag}${start}${task ? ' class="rt-tasks"' : ""}>${lis}</${tag}>`;
    }).join("");
  }

  // ---------------------------------------------------------------- quotes and callouts
  const CALLOUTS = {NOTE: "Note", TIP: "Tip", IMPORTANT: "Important", WARNING: "Warning", CAUTION: "Caution"};
  function quote(lines) {
    const body = lines.map((l) => l.replace(/^\s*>\s?/, ""));
    const m = body[0].match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][+-]?\s*(.*)$/i);
    if (m) {
      const kind = m[1].toUpperCase(), title = m[2] ? inline(m[2]) : CALLOUTS[kind];
      return `<div class="rt-callout rt-callout--${kind.toLowerCase()}"><div class="rt-callout__title">${title}</div>${markdown(body.slice(1).join("\n"))}</div>`;
    }
    return `<blockquote>${markdown(body.join("\n"))}</blockquote>`;
  }

  // ---------------------------------------------------------------- blocks
  function blocks(text) {
    const out = [], lines = text.replace(/\t/g, "    ").split("\n");
    let para = [];
    const flush = () => { if (para.length) out.push(`<p>${para.map((p) => inline(p.trim())).join("<br>")}</p>`); para = []; };
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      let m;
      if (!l.trim()) { flush(); continue; }
      if ((m = l.match(/^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$/))) {
        flush();
        const lv = Math.min(m[1].length + 1, 5);                                     // # h2, ## h3, ### h4, #### and below h5
        out.push(`<h${lv} class="rt-h">${inline(m[2])}</h${lv}>`);
        continue;
      }
      if (/^ {0,3}([-*_])( *\1){2,} *$/.test(l)) { flush(); out.push("<hr>"); continue; }
      if (para.length && /^ {0,3}(=+|-+) *$/.test(l)) {                               // Setext heading under a paragraph line
        const t = para.pop(); flush();
        out.push(l.includes("=") ? `<h2 class="rt-h">${inline(t.trim())}</h2>` : `<h3 class="rt-h">${inline(t.trim())}</h3>`);
        continue;
      }
      if (/^ {0,3}>/.test(l)) {
        flush();
        const q = [];
        while (i < lines.length && /^ {0,3}>/.test(lines[i])) q.push(lines[i++]);
        i--; out.push(quote(q)); continue;
      }
      if (l.includes("|") && i + 1 < lines.length && isDelim(lines[i + 1]) && lines[i + 1].includes("|") === l.includes("|")) {
        flush();
        const rows = [];
        let j = i + 2;
        while (j < lines.length && lines[j].trim() && lines[j].includes("|")) rows.push(lines[j++]);
        out.push(table(l, lines[i + 1], rows));
        i = j - 1; continue;
      }
      if ((m = l.match(LI)) && m[1].length <= 3 && !(para.length && /\d/.test(m[2]) && m[2] !== "1." && m[2] !== "1)")) {
        flush();
        const region = [];
        let j = i;
        while (j < lines.length) {
          const x = lines[j];
          if (!x.trim()) {
            let k = j + 1;
            while (k < lines.length && !lines[k].trim()) k++;
            if (k < lines.length && (indentOf(lines[k]) >= 2 || LI.test(lines[k]))) { region.push(x); j++; continue; }
            break;
          }
          if (LI.test(x) || indentOf(x) >= 2 || (region.length && region[region.length - 1].trim() && !/^ {0,3}(#|>|```)/.test(x) && !x.includes("|"))) {
            region.push(x); j++; continue;                                                // a plain line right under an item continues it
          }
          break;
        }
        out.push(list(region));
        i = j - 1; continue;
      }
      para.push(l);
    }
    flush();
    return out.join("");
  }

  // footnotes: `[^id]: text` lines (outside code) are taken out, references become numbered buttons, the notes go last
  let FN = null;
  function render(text) {
    const src = String(text || "").split("\n"), keep = [], defs = new Map();
    let fence = null, last = null;
    for (const l of src) {
      const f = l.match(/^ {0,3}(```+|~~~+)/);
      if (f) { fence = fence ? (l.trim().startsWith(fence) ? null : fence) : f[1]; keep.push(l); last = null; continue; }
      const d = !fence && l.match(/^\[\^([^\]\s]+)\]:\s?(.*)$/);
      if (d) { last = d[1]; defs.set(last, d[2]); continue; }
      if (last && /^ {2,}\S/.test(l)) { defs.set(last, defs.get(last) + " " + l.trim()); continue; }
      last = null; keep.push(l);
    }
    if (!defs.size) { FN = null; return markdown(text); }
    const order = [];
    FN = {num: (id) => { if (!defs.has(id)) return 0; let i = order.indexOf(id); if (i < 0) { order.push(id); i = order.length - 1; } return i + 1; }};
    let html;
    try {
      html = markdown(keep.join("\n"));
      for (const id of defs.keys()) FN.num(id);
      html += `<section class="rt-footnotes"><ol>${order.map((id, i) =>
        `<li data-rt-fn-def="${i + 1}">${inline(defs.get(id))} <button type="button" class="rt-fnback" data-rt-fn-back="${i + 1}" aria-label="Back to the text">↩</button></li>`).join("")}</ol></section>`;
    } finally { FN = null; }
    return html;
  }

  function fencedCode(lang, code, done) {
    const attrs = ` data-rt-lang="${E(lang.split(/\s/)[0].toLowerCase())}"${done ? ' data-rt-done="1"' : ""}`;
    if (typeof root.codeBlock === "function") {
      try {
        const block = root.codeBlock(lang, code, done);
        if (typeof block === "string" && block.includes('<div class="st-code"')) {
          return block.replace('<div class="st-code"', '<div class="st-code"' + attrs);
        }
      } catch (err) {
        // A native code block may fail while the surrounding Markdown is still usable.
      }
    }
    const buttons = done ? `<div class="st-code__btns"><button class="st-btn" type="button" data-rt-copy-code>Copy</button></div>` : "";
    return `<div class="st-code"${attrs}><div class="st-code__head"><span>${E(lang || "code")}</span>${buttons}</div><pre><code>${E(code)}</code></pre></div>`;
  }

  // Split fenced code from the blocks around it, including while the closing fence is still streaming.
  function markdown(text) {
    let html = "", rest = String(text || "");
    for (;;) {
      const m = rest.match(/(^|\n)(```+|~~~+)([^\n`]*)\n/);   // indented fences belong to a list item: list() handles them
      if (!m) { html += blocks(rest); break; }
      html += blocks(rest.slice(0, m.index));
      rest = rest.slice(m.index + m[0].length);
      const close = new RegExp("(^|\\n)" + m[2][0] + "{" + m[2].length + ",}[ \\t]*(\\n|$)");
      const end = rest.match(close);
      const lang = m[3].trim();
      if (!end) { html += fencedCode(lang, rest, false); break; }
      html += fencedCode(lang, rest.slice(0, end.index), true);
      rest = rest.slice(end.index + end[0].length);
    }
    return html;
  }

  // ---------------------------------------------------------------- copy a table
  function tableText(t, kind) {
    const rows = [...t.querySelectorAll("tr")].map((tr) => [...tr.children].map((c) => c.textContent.trim()));
    if (kind === "csv") return rows.map((r) => r.map((c) => (/[",\n]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c)).join(",")).join("\r\n");
    const esc = (c) => c.replace(/\|/g, "\\|");
    const head = rows.shift() || [];
    return [`| ${head.map(esc).join(" | ")} |`, `| ${head.map(() => "---").join(" | ")} |`, ...rows.map((r) => `| ${r.map(esc).join(" | ")} |`)].join("\n");
  }

  const api = {markdown: render, blocks, inline, tableText};
  root.StrataRichText = api;
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  // ---------------------------------------------------------------- hook into the page
  try {
    render.original = root.markdown;
    root.markdown = render;                         // app.js's answerMarkdown() calls the global markdown() by name
    // equations on by default, once: after that the drawer's "Render math" switch is the user's choice again
    if (typeof settings !== "undefined" && typeof store !== "undefined" && !store.get("richtext.mathDefault", false)) {
      settings.math = true; store.set("sampling", settings); store.set("richtext.mathDefault", true);
    }
    document.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-rt-copy-code], .rt-c--ai [data-code-copy]");
      const code = button?.closest(".st-code")?.querySelector(":scope > pre");
      if (!code) return;
      try {
        if (typeof root.copyText === "function") await root.copyText(code.textContent, button);
        else await navigator.clipboard.writeText(code.textContent);
        button.textContent = "Copied";
        setTimeout(() => { button.textContent = "Copy"; }, 1200);
      } catch (error) {
        if (typeof root.toast === "function") root.toast("warn", "Could not copy code", String(error.message || error));
      }
    });
    document.addEventListener("click", (e) => {
      const b = e.target.closest("[data-rt-copy]");
      if (!b?.closest("#chat, .rt-c--ai, .rt-pc__summary")) return;
      const t = b.closest(".rt-table")?.querySelector("table");
      if (!t) return;
      const text = tableText(t, b.dataset.rtCopy);
      if (typeof copyText === "function") copyText(text, b); else navigator.clipboard.writeText(text);
      const was = b.textContent; b.textContent = "Copied"; setTimeout(() => { b.textContent = was; }, 1200);
    });
    if (typeof renderChat === "function") renderChat();
    document.documentElement.dataset.richtext = "1";
  } catch (e) { console.warn("richtext: not hooked in", e); }
})(typeof globalThis !== "undefined" ? globalThis : this);
