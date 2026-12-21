// richtext-themes.js - the Themes panel (local add-on): pick a look for the whole page, the way VS Code has themes.
// Each theme overrides Strata's own colour and shape tokens (richtext.css, "Themes" section) by setting
// <html data-look="...">. The header's sun/moon button still flips light/dark underneath: every theme is
// written for both bases, so "Hacker + dark" and "Professional + light" both work. The choice is kept per
// device in localStorage, like the Appearance panel's fonts.
"use strict";
(function (W) {
  const KEY = "strata.look.theme";
  const THEMES = [
    ["default", "Strata", "The look you have now: light or dark, green accent", "#10b981", "#f9fafb", "#221e1f"],
    ["hacker", "Hacker", "Near-black, phosphor green, everything monospace", "#2bd94a", "#050805", "#b8ffb8"],
    ["professional", "Professional", "Slate blues, sharp corners, corporate calm", "#2563eb", "#f4f6f8", "#1a2230"],
    ["sunburn", "Sunburn", "Warm cream paper, orange accent, soft corners", "#ea580c", "#fff8ef", "#3a2418"],
    ["reader", "Reader", "Paper-white, high contrast, minimal chrome", "#1a1a1a", "#ffffff", "#111111"],
    ["magazine", "Magazine", "Editorial serif, warm ivory, book-like feel", "#8b5e34", "#faf6ee", "#2a2018"],
    ["catppuccin", "Catppuccin", "Soft pastel lavender-pink; the everything-matches one", "#cba6f7", "#1e1e2e", "#cdd6f4"],
    ["dracula", "Dracula", "Vampire purple and pink on deep charcoal", "#ff79c6", "#282a36", "#f8f8f2"],
    ["rosepine", "Rose Pine", "Elegant low-contrast plum, warm natural accents", "#eb6f92", "#191724", "#e0def4"],
    ["nord", "Nord", "Arctic cool, frosty and quiet; low saturation", "#88c0d0", "#2e3440", "#d8dee9"],
    ["cyberpunk", "Cyberpunk", "Electric neon on deep black; futuristic glow", "#ff2a6d", "#01012b", "#e8f4ff"],
  ];
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const get = () => { try { return localStorage.getItem(KEY) || "default"; } catch (e) { return "default"; } };
  const put = (id) => { try { localStorage.setItem(KEY, id); } catch (e) { /* storage blocked */ } };

  function apply(id) {
    const root = document.documentElement;
    if (id && id !== "default") root.dataset.look = id; else delete root.dataset.look;   // "default" = Strata's own tokens
    // charts and diagrams redraw themselves when data-theme changes; nudge them when the look changes too
    W.dispatchEvent(new Event("strata:look"));
  }
  apply(get());

  if (!W.StrataSidebar) return;
  const panel = W.StrataSidebar.register({id: "themes", icon: "◐", title: "Themes", mount(el) {
    el.addEventListener("click", (e) => {
      const b = e.target.closest("[data-theme-id]"); if (!b) return;
      put(b.dataset.themeId); apply(b.dataset.themeId); draw();
    });
  }, show: () => draw()});

  function draw() {
    const el = panel.el; if (!el) return;
    const cur = get();
    el.innerHTML = `<div class="rt-themes">
      <div class="rt-sb__sec">Pick a look</div>
      <div class="rt-themes__grid">` + THEMES.map((t) => {
        const on = cur === t[0];
        return `<button type="button" class="rt-themes__card${on ? " rt-themes__card--on" : ""}" data-theme-id="${E(t[0])}" aria-pressed="${on}">
          <span class="rt-themes__swatch" aria-hidden="true">
            <span style="background:${E(t[4])}"></span><span style="background:${E(t[3])}"></span><span style="background:${E(t[5])}"></span>
          </span>
          <b>${E(t[1])}</b><small>${E(t[2])}</small></button>`;
      }).join("") + `</div>
      <div class="rt-f__note">Each theme works with the header's light/dark button - the colours adapt to both.
      Your choice is kept on this device. Fonts and sizes stay as you set them in Appearance.</div></div>`;
  }
  W.StrataThemes = {apply, get, themes: THEMES};
})(window);