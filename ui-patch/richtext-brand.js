/* richtext-brand.js - Alter's name where the person sees it, a readable saved chat, and light/dark on the phone.

   Save this chat: "alter-chat-<date>.md", titled with the first question; replies are headed "Alter"; each reply's steps are one short list
   of what they were for, not the pages they read, and the thinking is left out. Shift+click saves everything (thinking and the full output of
   every step), as before. The empty chat says "Alter runs on this PC". The phone's ⋯ menu gets "Light mode" / "Dark mode". */
(function (W) {
  const E = (s) => String(s == null ? "" : s);
  const stamp = () => { const d = new Date(), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}-${p(d.getHours())}-${p(d.getMinutes())}`; };
  const PURPOSE = ["description", "objective", "query", "goal", "title", "why", "question", "path", "folder", "url"];
  function purpose(t) {
    const a = (t && t.arguments) || {};
    for (const k of PURPOSE) if (typeof a[k] === "string" && a[k].trim()) return a[k].trim().replace(/\s+/g, " ").slice(0, 160);
    if (Array.isArray(a.urls) && a.urls[0]) return "Read " + a.urls.slice(0, 3).join(", ");
    if (Array.isArray(a.symbols) && a.symbols.length) return "Prices: " + a.symbols.join(", ");
    if (typeof a.command === "string") return a.command.replace(/\s+/g, " ").slice(0, 160);
    return "";
  }
  function model() { try { return typeof health !== "undefined" && health && health.model && health.model !== "strata" ? health.model : ""; } catch (e) { return ""; } }

  function save(full) {
    const all = typeof messages !== "undefined" ? messages : [];
    if (!all.length) { if (typeof toast === "function") toast("info", "Nothing to save yet"); return; }
    const first = (all.find((m) => m.role === "user") || {}).text || "Chat";
    const title = first.split("\n")[0].trim().slice(0, 90) + (first.split("\n")[0].length > 90 ? "…" : "");
    const when = new Date().toLocaleString(undefined, {day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit"});
    let md = `# ${title}\n\n*Saved from Alter on ${when}${model() ? ` · model ${model()}` : ""}*\n\n`;
    for (const m of all) {
      if (m.role === "user") { md += `---\n\n## You\n\n${E(m.text)}\n\n`; continue; }
      md += `## Alter\n\n`;
      if (full && m.reasoning) md += `<details><summary>Thinking</summary>\n\n${m.reasoning}\n\n</details>\n\n`;
      const ran = (m.tools || []).filter((t) => t.result != null || t.state === "error");
      if (ran.length && full) {
        md += ran.map((t) => `<details><summary>Step: ${t.server ? `${t.server} / ` : ""}${t.tool || t.name}${t.ok === false ? " (error)" : ""}</summary>\n\n` +
          "```json\n" + JSON.stringify(t.arguments || {}, null, 2) + "\n```\n\n```\n" + E(t.result) + "\n```\n\n</details>\n\n").join("");
      } else if (ran.length) {
        md += `<details><summary>${ran.length} ${ran.length === 1 ? "step" : "steps"}</summary>\n\n` +
          ran.map((t) => `- ${purpose(t) || (t.tool || t.name)}${t.ok === false ? " *(failed)*" : ""}`).join("\n") + "\n\n</details>\n\n";
      }
      md += `${E(m.text || m.error || "")}\n\n`;
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([md], {type: "text/markdown"}));
    a.download = `alter-chat-${stamp()}${full ? "-full" : ""}.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  const btn = document.getElementById("export-btn");
  if (btn) {
    btn.onclick = (e) => save(!!(e && e.shiftKey));
    btn.title = "Save this chat as Markdown (Shift+click: with the thinking and every step's full output)";
  }

  // the empty chat: Alter, not the model's file name (or "strata" while it connects)
  const sub = document.getElementById("chat-empty-sub");
  const SUB = "Alter runs on this PC. Nothing leaves it.";
  if (sub) { const fix = () => { if (sub.textContent !== SUB) sub.textContent = SUB; }; fix(); new MutationObserver(fix).observe(sub, {childList: true, characterData: true, subtree: true}); }

  // light / dark in the phone's ⋯ menu (the header's sun button is not shown on a phone)
  const items = () => document.querySelector(".rt-msheet__items");
  const themeBtn = () => document.getElementById("theme-btn");
  function addTheme() {
    const box = items(), sheet = document.querySelector(".rt-msheet");
    if (!box || !sheet || sheet.dataset.kind !== "panels" || box.querySelector("[data-rt-theme]") || !themeBtn()) return;
    const dark = document.documentElement.dataset.theme === "dark";
    const b = document.createElement("button"); b.type = "button"; b.className = "rt-msheet__item"; b.dataset.rtTheme = "";
    b.innerHTML = `<span class="rt-msheet__ico">${dark ? "☀" : "☾"}</span><span>${dark ? "Light mode" : "Dark mode"}</span>`;
    b.addEventListener("click", (e) => { e.stopPropagation(); themeBtn().click(); const s = document.querySelector(".rt-msheet"); if (s) s.hidden = true; });
    box.prepend(b);
  }
  new MutationObserver(addTheme).observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"]});
})(window);
