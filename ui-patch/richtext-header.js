// richtext-header.js - Alter's header and chat list (local add-on).
// Header: a brand mark and wordmark, Chat always visible and the rarer views (Monitor, About, Images, Experts) in a
// "More" menu; the status pill and buttons are restyled in richtext.css.
// Chat list: drag its right edge to set the width (remembered per device; double-click the edge for the default),
// Ctrl+\ to collapse or open it.
"use strict";
(function (W) {
  const header = document.querySelector("header.st-header");
  if (!header) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  // Let Strata own its capsule when it updates normally. A stuck placeholder can
  // read the same metrics directly, and gives control back on a native update.
  const pillText = header.querySelector("#pill-text");
  if (pillText) {
    const pill = pillText.closest(".st-pill");
    const connecting = (text) => /^connecting(?:[.…]*)$/i.test(text.trim());
    const quantity = (value) => Number.isFinite(value) && value >= 0 ? value.toLocaleString() : "";
    let owned = null, misses = 0, lastHealth = 0, loaded = null;

    function capsule(live) {
      const state = String(live.state || "").toLowerCase(), phase = String(live.phase || "").toLowerCase();
      if (["reading", "prefill"].includes(state) || phase === "prefill" || phase === "reading") {
        const read = quantity(live.prompt_read), total = quantity(live.prompt_total);
        return ["reading", "Reading prompt" + (read && total ? ` · ${read}/${total}` : "")];
      }
      if (state === "generating") {
        const rate = Number.isFinite(live.tok_s) && live.tok_s > 0 ? `${live.tok_s.toFixed(1)} tok/s` : "";
        const count = quantity(live.generated);
        return ["generating", "Generating" + (rate ? ` · ${rate}` : count ? ` · ${count} tokens` : "")];
      }
      if (live.queued > 0 || state === "queued") return ["queued", "Waiting for model"];
      if (state === "idle") return [loaded === false ? "offline" : "idle", loaded === false ? "No model loaded" : "Idle"];
      return ["working", "Model working"];
    }

    function shouldRead() {
      return !document.hidden && (connecting(pillText.textContent) || owned === pillText.textContent);
    }

    function paint(state, text) {
      if (!shouldRead()) return;
      if (pill) pill.dataset.state = state;
      if (pillText.textContent !== text) pillText.textContent = text;
      owned = text;
    }

    async function readState() {
      let delay = 1200;
      if (shouldRead()) {
        try {
          const response = await fetch("/metrics", {cache: "no-store", signal: AbortSignal.timeout(2500)});
          if (!response.ok) throw new Error(String(response.status));
          const {live} = await response.json();
          if (typeof live?.state !== "string" || !live.state) throw new Error("Missing model state");
          misses = 0;
          if (live.state === "idle" && Date.now() - lastHealth >= 8000) {
            lastHealth = Date.now();
            try {
              const health = await fetch("/health", {cache: "no-store", signal: AbortSignal.timeout(1500)});
              if (health.ok) {
                const data = await health.json();
                loaded = typeof data.loaded === "boolean" ? data.loaded : null;
              }
            } catch (err) { loaded = null; }
          }
          const [state, text] = capsule(live);
          paint(state, text);
          if (state === "generating" || state === "reading") delay = 600;
        } catch (err) {
          if (++misses >= 2) paint("offline", "Model status unavailable");
          delay = 2200;
        }
      } else if (!document.hidden) {
        owned = null;
        misses = 0;
      }
      setTimeout(readState, delay);
    }
    setTimeout(readState, 1600);
  }

  // ------------------------------------------------------------------ brand
  const brand = header.querySelector(".st-header__brand");
  if (brand) {
    brand.href = "https://github.com/tuhinrawat/alter";
    brand.title = "Alter - running on Strata";
    brand.dataset.alter = "1";
    brand.innerHTML = `<span class="rt-brand__mark" aria-hidden="true"><svg viewBox="0 0 32 32">
        <defs><linearGradient id="rt-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#34d399"/><stop offset=".55" stop-color="#22d3ee"/><stop offset="1" stop-color="#a78bfa"/></linearGradient></defs>
        <path d="M16 3 28.4 9.7 16 16.4 3.6 9.7Z" fill="url(#rt-bg)"/>
        <path d="M3.6 15.4 16 22.1 28.4 15.4" fill="none" stroke="url(#rt-bg)" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round" opacity=".85"/>
        <path d="M3.6 21.9 16 28.6 28.4 21.9" fill="none" stroke="url(#rt-bg)" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round" opacity=".6"/></svg></span>
      <span class="rt-brand__word">Alter</span><span class="rt-brand__tag">local&nbsp;AI</span>`;
  }

  // ------------------------------------------------------------------ views: Chat visible, the rest in a menu
  const tabs = header.querySelector(".st-tabs");
  if (tabs) {
    tabs.classList.add("rt-tabs");
    const more = document.createElement("div");
    more.className = "rt-viewmenu";
    more.innerHTML = `<button type="button" class="rt-viewmenu__btn" aria-haspopup="menu" aria-expanded="false"><span class="rt-viewmenu__label">More</span><span aria-hidden="true">▾</span></button>
      <div class="rt-viewmenu__list" role="menu" hidden></div>`;
    tabs.append(more);
    const btn = more.querySelector(".rt-viewmenu__btn"), list = more.querySelector(".rt-viewmenu__list");
    const others = () => [...tabs.querySelectorAll(".st-tab")].filter((b) => b.dataset.tab !== "chat" && !b.hidden);
    function sync() {
      const sel = others().find((b) => b.getAttribute("aria-selected") === "true");
      more.classList.toggle("rt-viewmenu--on", !!sel);
      more.querySelector(".rt-viewmenu__label").textContent = sel ? sel.textContent.trim() : "More";
    }
    function open(v) {
      if (v) {
        list.innerHTML = others().map((b) => `<button type="button" role="menuitem" data-view="${E(b.dataset.tab)}" aria-current="${b.getAttribute("aria-selected") === "true"}">
          ${b.querySelector("svg") ? b.querySelector("svg").outerHTML : ""}<span>${E(b.textContent.trim())}</span></button>`).join("");
      }
      list.hidden = !v;
      btn.setAttribute("aria-expanded", String(v));
    }
    btn.addEventListener("click", (e) => { e.stopPropagation(); open(list.hidden); });
    list.addEventListener("click", (e) => {
      const it = e.target.closest("[data-view]"); if (!it) return;
      const t = tabs.querySelector(`.st-tab[data-tab="${it.dataset.view}"]`);
      if (t) t.click();
      open(false); sync();
    });
    document.addEventListener("click", (e) => { if (!more.contains(e.target)) open(false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") open(false); });
    new MutationObserver(sync).observe(tabs, {attributes: true, subtree: true, attributeFilter: ["aria-selected", "hidden"]});
    sync();
  }

  // ------------------------------------------------------------------ chat list: resizable, collapsible
  const side = document.getElementById("sidebar");
  if (side) {
    const KEY = "strata.side.w", MIN = 200, MAX = 480, DEF = 272;
    const setW = (w) => document.documentElement.style.setProperty("--rt-side-w", Math.max(MIN, Math.min(MAX, w)) + "px");
    try { const w = +localStorage.getItem(KEY); if (w) setW(w); } catch (e) { /* storage blocked */ }
    const grip = document.createElement("div");
    grip.className = "rt-side__grip";
    grip.title = "Drag to resize · double-click for the default width";
    grip.setAttribute("aria-hidden", "true");
    side.append(grip);
    grip.addEventListener("pointerdown", (e) => {
      if (side.dataset.open !== "true") return;
      e.preventDefault();
      grip.setPointerCapture(e.pointerId);
      const left = side.getBoundingClientRect().left;
      document.body.classList.add("rt-resizing");
      const move = (ev) => setW(ev.clientX - left);
      const up = () => {
        grip.removeEventListener("pointermove", move);
        document.body.classList.remove("rt-resizing");
        try { localStorage.setItem(KEY, String(parseInt(getComputedStyle(document.documentElement).getPropertyValue("--rt-side-w")) || DEF)); } catch (err) {}
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", up, {once: true});
    });
    grip.addEventListener("dblclick", () => { setW(DEF); try { localStorage.removeItem(KEY); } catch (e) {} });
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "\\") { e.preventDefault(); const t = document.getElementById("sidebar-toggle"); if (t) t.click(); }
    });
  }
})(window);
