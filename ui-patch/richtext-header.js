// richtext-header.js - Alter's header and chat list (local add-on).
// Header: a brand mark and wordmark, Chat always visible and the rarer views (Monitor, About, Images, Experts) in a
// "More" menu. The engine capsule keeps status visible and groups compact controls.
// Chat list: drag its right edge to set the width (remembered per device; double-click the edge for the default),
// Ctrl+\ to collapse or open it.
"use strict";
(function (W) {
  const header = document.querySelector("header.st-header");
  if (!header) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  // Keep the Monitor's current readings in the header without a second poll.
  const hardwarePanel = document.createElement("section");
  hardwarePanel.className = "rt-header-hardware";
  const hardwareLabels = ["GPU load", "VRAM", "GPU temp", "Power", "CPU", "System RAM", "Experts in VRAM"];
  hardwarePanel.innerHTML = `<button type="button" class="rt-header-hardware__toggle" aria-expanded="false"
    aria-controls="rt-header-hardware-values">System</button>
    <dl id="rt-header-hardware-values" aria-label="Live system readings from Strata Monitor">
      ${hardwareLabels.map((label) => `<div><dt>${label}</dt><dd>—</dd></div>`).join("")}
    </dl>`;
  const hardwareToggle = hardwarePanel.querySelector("button"), hardwareValues = [...hardwarePanel.querySelectorAll("dd")];
  const showHardware = (open) => hardwareToggle.setAttribute("aria-expanded", String(open));
  hardwareToggle.addEventListener("click", () => showHardware(hardwareToggle.getAttribute("aria-expanded") !== "true"));
  document.addEventListener("click", (event) => { if (!hardwarePanel.contains(event.target)) showHardware(false); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && hardwareToggle.getAttribute("aria-expanded") === "true") {
      showHardware(false);
      hardwareToggle.focus();
    }
  });
  const number = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0;
  const measure = (value, unit) => number(value) ? `${Math.round(value)}${unit}` : "—";
  const gib = (bytes) => (bytes / 1073741824).toFixed(1);
  function memory(used, total) {
    if (!number(used)) return "—";
    return `${gib(used)}${number(total) && total > 0 ? `/${gib(total)}` : ""} GiB`;
  }
  function paintHardware(metrics) {
    const {hardware: h = {}, engine = {}} = metrics || {};
    const resident = engine?.nemochonk?.experts?.vram;
    const experts = number(resident) ? resident : engine?.expert_slots;
    const values = [
      measure(h?.gpu_util, "%"), memory(h?.gpu_mem_used, h?.gpu_mem_total), measure(h?.gpu_temp, " °C"),
      measure(h?.gpu_power, " W"), measure(h?.cpu, "%"), memory(h?.ram_used, h?.ram_total),
      number(experts) ? Math.round(experts).toLocaleString() : "—",
    ];
    hardwareValues.forEach((node, index) => {
      if (node.textContent !== values[index]) node.textContent = values[index];
      node.title = values[index] === "—" ? "Not reported by Strata" : `${hardwareLabels[index]} ${values[index]}`;
    });
  }
  async function readMetrics() {
    const response = await fetch("/metrics", {cache: "no-store", signal: AbortSignal.timeout(2500)});
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  // Let Strata own its capsule when it updates normally. A stuck placeholder can
  // read the same metrics directly, and gives control back on a native update.
  const pillText = header.querySelector("#pill-text");
  if (pillText) {
    const pill = pillText.closest(".st-pill");
    const notice = document.createElement("span");
    notice.hidden = true;
    notice.setAttribute("role", "status");
    pillText.after(notice);
    const connecting = (text) => /^connecting(?:[.…]*)$/i.test(text.trim());
    const quantity = (value) => Number.isFinite(value) && value >= 0 ? value.toLocaleString() : "";
    const NO_PROGRESS_MS = 45000;
    let owned = null, misses = 0, lastHealth = 0, loaded = null, observation = null;

    function capsule(live) {
      const state = String(live.state || "").toLowerCase(), phase = String(live.phase || "").toLowerCase();
      if (state === "error" || state === "failed") return ["failed", "Request failed"];
      if (state === "idle" && live.queued <= 0) return [loaded === false ? "offline" : "idle", loaded === false ? "No model loaded" : "Idle"];
      if (state === "generating") {
        const rate = Number.isFinite(live.tok_s) && live.tok_s > 0 ? `${live.tok_s.toFixed(1)} tok/s` : "";
        const count = quantity(live.generated);
        return ["generating", "Generating" + (rate ? ` · ${rate}` : count ? ` · ${count} tokens` : "")];
      }
      if (["reading", "prefill"].includes(state) || (["working", "busy", "running"].includes(state) && /^(prefill|reading(?: the prompt)?)$/.test(phase))) {
        const read = quantity(live.prompt_read), total = quantity(live.prompt_total);
        return ["reading", "Reading prompt" + (read && total ? ` · ${read}/${total}` : "")];
      }
      if (live.queued > 0 || state === "queued") return ["queued", "Waiting for model"];
      if (state === "idle") return [loaded === false ? "offline" : "idle", loaded === false ? "No model loaded" : "Idle"];
      return ["working", "Model working"];
    }

    function shouldRead() {
      return !document.hidden && (connecting(pillText.textContent) || owned === pillText.textContent);
    }

    function noProgress(state, live) {
      if (state !== "reading" && state !== "generating") { observation = null; return false; }
      const now = Date.now(), elapsed = live.elapsed_s;
      const counter = state === "reading" ? live.prompt_read : live.generated;
      const tokenCount = Number.isFinite(counter) ? counter : null;
      const elapsedReset = Number.isFinite(elapsed) && Number.isFinite(observation?.elapsed) && elapsed < observation.elapsed;
      if (observation?.state !== state || elapsedReset || (tokenCount !== null && tokenCount !== observation.counter)) {
        observation = {state, elapsed, counter: tokenCount, since: now};
      } else if (Number.isFinite(elapsed)) {
        observation.elapsed = elapsed;
      }
      return now - observation.since >= NO_PROGRESS_MS;
    }

    function showNotice(kind = "", text = "", detail = "") {
      if (pill) {
        if (kind) pill.dataset.alterNotice = kind;
        else delete pill.dataset.alterNotice;
      }
      pillText.hidden = !!kind;
      notice.hidden = !kind;
      if (notice.textContent !== text) notice.textContent = text;
      notice.title = detail;
    }

    function requestFailed() {
      return W.StrataCode?.mode() === "code" ? W.StrataCode.requestFailed?.() : W.StrataRichLive?.requestFailed?.();
    }

    function paint(state, text) {
      if (!shouldRead()) return;
      if (pill) pill.dataset.state = state;
      if (pillText.textContent !== text) pillText.textContent = text;
      owned = text;
    }

    async function readState() {
      let delay = 2000;
      if (!document.hidden) {
        let sampledHardware = false;
        try {
          const metrics = await readMetrics();
          paintHardware(metrics);
          sampledHardware = true;
          const {live} = metrics;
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
          const quiet = noProgress(state, live);
          paint(state, text);
          if (state === "failed" || (requestFailed() && (quiet || state === "idle" || state === "offline"))) {
            showNotice("failed", "Request failed", "See the request’s error in Chat or Code.");
          } else if (quiet) {
            showNotice("quiet", "No progress reported", "No token progress has been reported for 45 seconds. Check Monitor or stop the request if it is stuck.");
          } else showNotice();
          if (shouldRead() && (state === "generating" || state === "reading")) delay = 600;
          if (!shouldRead()) owned = null;
        } catch (err) {
          observation = null;
          if (++misses >= 2) {
            if (!sampledHardware) paintHardware(null);
            if (requestFailed()) showNotice("failed", "Request failed", "See the request’s error in Chat or Code.");
            else {
              let health;
              try {
                const response = await fetch("/health", {cache: "no-store", signal: AbortSignal.timeout(1500)});
                if (response.ok) health = await response.json();
              } catch (error) { /* a second failed probe leaves connectivity unknown */ }
              if (health?.loaded === true) {
                showNotice("quiet", "Live speed unavailable", "The model still reports loaded. Alter cannot read its live telemetry right now.");
              } else if (health?.loaded === false && health.status !== "offline") {
                showNotice("quiet", "Model not loaded", "Strata reports no loaded model. Check Switcher for its current state.");
              } else {
                showNotice("quiet", "Model connection unavailable", "Alter could not confirm engine health or read live telemetry.");
              }
            }
          }
          delay = 2200;
        }
      } else observation = null;
      setTimeout(readState, delay);
    }
    setTimeout(readState, 1600);
  } else {
    async function readHardware() {
      if (!document.hidden) {
        try { paintHardware(await readMetrics()); }
        catch (error) { paintHardware(null); }
      }
      setTimeout(readHardware, 2000);
    }
    readHardware();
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

  const appearance = document.getElementById("appearance");
  if (appearance && !header.querySelector("#theme-btn")) {
    const theme = document.createElement("button");
    theme.id = "theme-btn";
    theme.type = "button";
    theme.className = "st-btn st-btn--icon";
    theme.innerHTML = `<svg class="st-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path/></svg>`;
    const root = document.documentElement;
    const isDark = () => root.dataset.theme === "dark";
    const syncTheme = () => {
      const label = isDark() ? "Switch to light mode" : "Switch to dark mode";
      theme.title = label;
      theme.setAttribute("aria-label", label);
      theme.querySelector("path").setAttribute("d", isDark()
        ? "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"
        : "M20.9 13.3A9 9 0 0 1 10.7 3.1 9 9 0 1 0 20.9 13.3Z");
    };
    theme.addEventListener("click", () => {
      appearance.value = isDark() ? "light" : "dark";
      appearance.dispatchEvent(new Event("change", {bubbles: true}));
    });
    new MutationObserver(syncTheme).observe(root, {attributes: true, attributeFilter: ["data-theme"]});
    syncTheme();
    header.append(theme);
  }

  const pill = header.querySelector("#pill");
  const nativeModelButton = document.getElementById("unload-btn");
  const about = header.querySelector('.st-tab[data-tab="about"]');
  let modelButton = header.querySelector("#unload-btn");
  if (!modelButton && nativeModelButton && about) {
    // Newer Strata runs its native model action only while About is active.
    modelButton = document.createElement("button");
    modelButton.type = "button";
    modelButton.className = "st-btn st-btn--secondary";
    const hint = document.getElementById("model-hint");
    const syncModel = () => {
      modelButton.textContent = nativeModelButton.textContent;
      modelButton.disabled = nativeModelButton.disabled;
      modelButton.title = nativeModelButton.title || hint?.textContent || "";
    };
    const modelObserver = new MutationObserver(syncModel);
    modelObserver.observe(nativeModelButton, {
      attributes: true, attributeFilter: ["disabled", "title"], childList: true, characterData: true, subtree: true
    });
    if (hint) modelObserver.observe(hint, {childList: true, characterData: true, subtree: true});
    modelButton.addEventListener("click", () => {
      about.click();
      nativeModelButton.click();
    });
    syncModel();
  }
  modelButton?.classList.add("rt-engine__model");

  if (pill) {
    const engine = document.createElement("details");
    engine.className = "rt-engine";
    engine.innerHTML = `<summary aria-label="Engine status and controls"><span class="rt-engine__chevron" aria-hidden="true">▾</span></summary>
      <div class="rt-engine__controls" aria-label="Engine controls"></div>`;
    pill.before(engine);
    engine.before(hardwarePanel);
    const summary = engine.querySelector("summary");
    const controls = engine.querySelector(".rt-engine__controls");
    summary.insertBefore(pill, summary.lastElementChild);
    const update = header.querySelector(".rt-turbo");
    if (update) controls.append(update);
    if (modelButton) {
      const phone = matchMedia("(max-width: 720px)");
      const placeModelButton = () => {
        if (phone.matches) controls.append(modelButton);
        else engine.after(modelButton);
      };
      phone.addEventListener("change", placeModelButton);
      placeModelButton();
    }
    document.addEventListener("click", (event) => {
      if (!engine.contains(event.target)) engine.open = false;
    });
    engine.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !engine.open) return;
      engine.open = false;
      summary.focus();
    });
  }
  if (!hardwarePanel.isConnected) header.append(hardwarePanel);

  // ------------------------------------------------------------------ chat list: resizable, collapsible
  const side = document.getElementById("sidebar");
  if (side) {
    const KEY = "strata.side.w", MIN = 200, MAX = 480, DEF = side.classList.contains("rt-dock") ? 288 : 272;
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
        grip.removeEventListener("lostpointercapture", up);
        document.body.classList.remove("rt-resizing");
        try { localStorage.setItem(KEY, String(parseInt(getComputedStyle(document.documentElement).getPropertyValue("--rt-side-w")) || DEF)); } catch (err) {}
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("lostpointercapture", up);
    });
    grip.addEventListener("dblclick", () => { setW(DEF); try { localStorage.removeItem(KEY); } catch (e) {} });
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "\\") { e.preventDefault(); const t = document.getElementById("sidebar-toggle"); if (t) t.click(); }
    });
  }
})(window);
