// richtext-mobile.js - Alter Remote R3: a phone layout for the same page (local add-on; desktop is unchanged).
// Under 720 px wide: the chat list becomes a full-screen drawer behind a ☰ button, the side-panel strip becomes a ⋯ menu
// (a bottom sheet with every panel, Monitor, About and Unload), side panels open full screen, the header loses what does
// not fit, and the message box respects the phone's safe areas. The page also gets home-screen app tags when served
// through Alter Remote (the gateway serves the icons and manifest).
"use strict";
(function (W) {
  const header = document.querySelector("header.st-header");
  if (!header) return;
  const phone = W.matchMedia("(max-width: 720px)");
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  // ------------------------------------------------------------------ header buttons (shown on phones only, by CSS)
  const chatsBtn = document.createElement("button");
  chatsBtn.type = "button"; chatsBtn.className = "st-btn st-btn--icon rt-m__chats"; chatsBtn.setAttribute("aria-label", "Chats");
  chatsBtn.innerHTML = `<span aria-hidden="true">☰</span>`;
  header.prepend(chatsBtn);
  const moreBtn = document.createElement("button");
  moreBtn.type = "button"; moreBtn.className = "st-btn st-btn--icon rt-m__more"; moreBtn.setAttribute("aria-label", "Panels and more");
  moreBtn.innerHTML = `<span aria-hidden="true">⋯</span><span class="rt-m__dot" hidden></span>`;
  header.append(moreBtn);

  const sidebar = document.getElementById("sidebar");
  const toggleChats = () => { const t = document.getElementById("sidebar-toggle"); if (t) t.click(); };
  chatsBtn.addEventListener("click", toggleChats);
  // picking a chat or starting a new one closes the drawer on a phone
  document.addEventListener("click", (e) => {
    if (!phone.matches || !sidebar || sidebar.dataset.open !== "true") return;
    if (e.target.closest("[data-open-chat], #sidebar-new")) setTimeout(() => { if (sidebar.dataset.open === "true") toggleChats(); }, 50);
  });

  // ------------------------------------------------------------------ the ⋯ sheet
  const sheet = document.createElement("div");
  sheet.className = "rt-msheet"; sheet.hidden = true;
  sheet.innerHTML = `<div class="rt-msheet__scrim"></div><div class="rt-msheet__card" role="dialog" aria-label="Panels"><div class="rt-msheet__grab"></div><div class="rt-msheet__items"></div></div>`;
  document.body.append(sheet);
  function openSheet() {
    const items = [...document.querySelectorAll(".rt-sbstrip__btn")].map((b) => {
      const badge = b.querySelector(".rt-sbstrip__badge");
      return `<button type="button" class="rt-msheet__item" data-pane="${E(b.dataset.pane)}"><span class="rt-msheet__ico">${b.querySelector("span").innerHTML}</span>
        <span>${E(b.title)}</span>${badge && !badge.hidden && badge.textContent ? `<em>${E(badge.textContent)}</em>` : ""}</button>`;
    });
    const tabs = [...document.querySelectorAll(".st-tabs .st-tab:not([hidden])")].filter((b) => !b.classList.contains("on") && b.getAttribute("aria-selected") !== "true")
      .map((b, i) => `<button type="button" class="rt-msheet__item" data-tab="${i}"><span class="rt-msheet__ico">◔</span><span>${E(b.textContent.trim())}</span></button>`);
    const unload = document.getElementById("unload-btn");
    sheet.querySelector(".rt-msheet__items").innerHTML = items.join("") + tabs.join("") +
      (unload && !unload.disabled ? `<button type="button" class="rt-msheet__item rt-msheet__item--warn" data-unload><span class="rt-msheet__ico">⏏</span><span>${E(unload.textContent.trim() || "Unload")} the model</span></button>` : "");
    sheet.dataset.kind = "panels";
    sheet.hidden = false;
  }
  const closeSheet = () => { sheet.hidden = true; };
  moreBtn.addEventListener("click", () => (sheet.hidden ? openSheet() : closeSheet()));
  sheet.addEventListener("click", (e) => {
    if (e.target.closest(".rt-msheet__scrim")) return closeSheet();
    if (sheet.dataset.kind !== "panels") return;
    const it = e.target.closest(".rt-msheet__item"); if (!it) return;
    closeSheet();
    if (it.dataset.pane) { const b = document.querySelector(`.rt-sbstrip__btn[data-pane="${it.dataset.pane}"]`); if (b) b.click(); }
    else if (it.dataset.tab !== undefined) {
      const tabs = [...document.querySelectorAll(".st-tabs .st-tab:not([hidden])")].filter((b) => !b.classList.contains("on") && b.getAttribute("aria-selected") !== "true");
      if (tabs[+it.dataset.tab]) tabs[+it.dataset.tab].click();
    } else if (it.hasAttribute("data-unload")) {
      if (confirm("Unload the model from the PC's memory? The next message loads it again.")) document.getElementById("unload-btn").click();
    }
  });
  // a dot on ⋯ when any panel has a badge (an approval waiting, a finished job)
  setInterval(() => {
    const any = [...document.querySelectorAll(".rt-sbstrip__badge")].some((b) => !b.hidden && b.textContent);
    moreBtn.querySelector(".rt-m__dot").hidden = !any;
  }, 2000);

  // ------------------------------------------------------------------ the message box: one row like ChatGPT / Claude on phones
  // [+] [text that grows] [send]. Everything else in the box's bar (Chat / Code, attach, new chat, save, settings,
  // terminal) moves into the + menu; the original buttons stay where they are and the menu clicks them.
  const form = document.getElementById("composer");
  const input = document.getElementById("input");
  if (form && input) {
    const plus = document.createElement("button");
    plus.type = "button"; plus.className = "rt-m__plus"; plus.setAttribute("aria-label", "More: mode, attach, settings");
    plus.innerHTML = `<span aria-hidden="true">+</span>`;
    form.insertBefore(plus, input);
    const SKIP = new Set(["file", "send-btn", "stop-btn", "composer-hint"]);
    const label = (b) => (b.getAttribute("aria-label") || b.title || b.textContent || "").trim();
    const ICON = {"attach-btn": "📎", "new-btn": "✚", "export-btn": "⤓", "sampling-btn": "⚙"};
    function openPlus() {
      const bar = form.querySelector(".st-composer__bar");
      const mode = bar.querySelector(".rt-mode");
      const modes = mode ? [...mode.querySelectorAll("button")] : [];
      const items = [...bar.children].filter((b) => b.matches("button") && !SKIP.has(b.id) && !b.hidden && !b.classList.contains("spacer") && !b.classList.contains("rt-plus") && !b.classList.contains("rt-barfolder"));
      sheet.querySelector(".rt-msheet__items").innerHTML =
        (modes.length ? `<div class="rt-msheet__seg">${modes.map((b, i) => `<button type="button" data-mode="${i}" aria-pressed="${b.getAttribute("aria-checked") === "true"}">${E(b.textContent.trim())}</button>`).join("")}</div>` : "") +
        items.map((b, i) => `<button type="button" class="rt-msheet__item" data-bar="${i}"><span class="rt-msheet__ico">${ICON[b.id] || (b.classList.contains("rt-term__toggle") ? "⌨" : "•")}</span><span>${E(label(b))}</span></button>`).join("");
      sheet.dataset.kind = "plus";
      sheet._bar = items; sheet._modes = modes;
      sheet.hidden = false;
    }
    plus.addEventListener("click", openPlus);
    sheet.addEventListener("click", (e) => {
      if (sheet.dataset.kind !== "plus") return;
      const m = e.target.closest("[data-mode]"), b = e.target.closest("[data-bar]");
      if (m) { sheet._modes[+m.dataset.mode].click(); closeSheet(); }
      else if (b) { closeSheet(); sheet._bar[+b.dataset.bar].click(); }
    }, true);
    // one line when empty; Strata's own autosize grows it as you type
    const fit = () => { if (phone.matches && !input.value) { input.rows = 1; input.style.height = ""; } else if (!phone.matches) input.rows = 2; };
    phone.addEventListener("change", fit); input.addEventListener("input", () => { if (!input.value) fit(); }); fit();
    // the + shows when Code mode is on (Strata's buttons carry the state)
    setInterval(() => {
      const code = W.StrataCode && W.StrataCode.mode && W.StrataCode.mode() === "code";
      plus.classList.toggle("rt-m__plus--code", !!code);
      plus.title = code ? "Code mode" : "Chat mode";
    }, 1000);
  }

  // ------------------------------------------------------------------ home-screen app tags (served by the Alter Remote gateway)
  const remote = !(window.AlterLocalWorkspace || location.port === "8080" && /^(127\.0\.0\.1|localhost)$/.test(location.hostname));
  if (remote) {
    const add = (tag, attrs) => { const el = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); document.head.append(el); };
    add("link", {rel: "manifest", href: "/_app/manifest.webmanifest"});
    add("link", {rel: "apple-touch-icon", href: "/_app/icon-180.png"});
    add("meta", {name: "apple-mobile-web-app-capable", content: "yes"});
    add("meta", {name: "mobile-web-app-capable", content: "yes"});
    add("meta", {name: "apple-mobile-web-app-status-bar-style", content: "black-translucent"});
    add("meta", {name: "apple-mobile-web-app-title", content: "Alter"});
    add("meta", {name: "theme-color", content: "#111315"});
    const vp = document.querySelector('meta[name="viewport"]');
    if (vp) vp.setAttribute("content", "width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content");
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/_app/sw.js", {scope: "/"}).catch(() => {});
  }
  W.StrataMobile = {openSheet, closeSheet, get phone() { return phone.matches; }};
})(window);
