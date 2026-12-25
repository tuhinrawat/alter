// richtext-themes.js - the Themes panel (local add-on): pick a look for the whole page, the way VS Code has themes.
// Each theme overrides Strata's own colour and shape tokens (richtext.css, "Themes" section) by setting
// <html data-look="...">. Single-mode presets are active in their matching mode. The header can
// switch to the other mode without replacing the saved preset.
"use strict";
(function (W) {
  const KEY = "strata.look.theme";
  const THEMES = [
    ["default", "Strata", "The look you have now: light or dark, green accent", "#10b981", "#f9fafb", "#221e1f"],
    ["hacker", "Hacker", "Near-black and phosphor green", "#2bd94a", "#050805", "#b8ffb8"],
    ["professional", "Professional", "Slate blues, sharp corners, corporate calm", "#2563eb", "#f4f6f8", "#1a2230"],
    ["sunburn", "Sunburn", "Warm cream paper, orange accent, soft corners", "#ea580c", "#fff8ef", "#3a2418"],
    ["reader", "Reader", "Paper-white, high contrast, minimal chrome", "#1a1a1a", "#ffffff", "#111111"],
    ["magazine", "Magazine", "Warm ivory and generous line spacing", "#8b5e34", "#faf6ee", "#2a2018"],
    ["catppuccin", "Catppuccin", "Soft pastel lavender-pink; the everything-matches one", "#cba6f7", "#1e1e2e", "#cdd6f4"],
    ["dracula", "Dracula", "Vampire purple and pink on deep charcoal", "#ff79c6", "#282a36", "#f8f8f2"],
    ["rosepine", "Rose Pine", "Elegant low-contrast plum, warm natural accents", "#eb6f92", "#191724", "#e0def4"],
    ["nord", "Nord", "Arctic cool, frosty and quiet; low saturation", "#88c0d0", "#2e3440", "#d8dee9"],
    ["cyberpunk", "Cyberpunk", "Electric neon on deep black; futuristic glow", "#ff2a6d", "#01012b", "#e8f4ff"],
  ];
  const DARK_THEMES = [
    ["tokyo-night", "Tokyo Night", "Deep navy with clear blue accents", "#7aa2f7", "#1a1b26", "#c0caf5"],
    ["everforest", "Everforest", "Warm gray-green with sage accents", "#a7c080", "#2d353b", "#d3c6aa"],
    ["gruvbox-dark", "Gruvbox Dark", "Warm charcoal, cream text and amber accents", "#fabd2f", "#282828", "#ebdbb2"],
    ["high-contrast-dark", "High Contrast Dark", "Near-black, white text and stronger outlines", "#8ed6ff", "#080a0d", "#ffffff"],
  ];
  const LIGHT_THEMES = [
    ["ayu-light", "Ayu Light", "Cool white, slate ink and orange accents", "#a6460b", "#f8f9fa", "#252c33"],
    ["flexoki-light", "Flexoki Light", "Warm paper and ink with muted teal accents", "#016960", "#fffcf0", "#100f0f"],
    ["high-contrast-light", "High Contrast Light", "White, near-black ink and strong outlines", "#003c92", "#ffffff", "#101820"],
  ];
  const presetMode = (id) => {
    if (DARK_THEMES.some(([key]) => key === id)) return "dark";
    if (LIGHT_THEMES.some(([key]) => key === id)) return "light";
    return "";
  };
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const get = () => { try { return localStorage.getItem(KEY) || "default"; } catch (e) { return "default"; } };
  const put = (id) => { try { localStorage.setItem(KEY, id); } catch (e) { /* storage blocked */ } };

  function apply(id) {
    const root = document.documentElement;
    if (id && id !== "default") root.dataset.look = id; else delete root.dataset.look;   // "default" = Strata's own tokens
    const mode = presetMode(id);
    if (mode) root.dataset.lookMode = mode; else delete root.dataset.lookMode;
    // charts and diagrams redraw themselves when data-theme changes; nudge them when the look changes too
    W.dispatchEvent(new Event("strata:look"));
  }
  apply(get());

  if (!W.StrataSidebar) return;
  const panel = W.StrataSidebar.register({id: "themes", icon: "◐", title: "Themes", mount(el) {
    el.addEventListener("click", (e) => {
      const b = e.target.closest("[data-theme-id]"); if (!b) return;
      const id = b.dataset.themeId;
      put(id);
      apply(id);
      const mode = presetMode(id);
      if (mode && document.documentElement.dataset.theme !== mode) document.getElementById("theme-btn")?.click();
      draw();
      el.querySelector(`[data-theme-id="${CSS.escape(id)}"]`)?.focus({preventScroll: true});
    });
  }, show: () => draw()});

  function draw() {
    const el = panel.el; if (!el) return;
    const cur = get();
    const group = (title, themes) => `<div class="rt-sb__sec">${title}</div><div class="rt-themes__grid">` +
      themes.map(([id, name, description, accent, background, ink]) => {
        const on = cur === id;
        return `<button type="button" class="rt-themes__card${on ? " rt-themes__card--on" : ""}" data-theme-id="${E(id)}" aria-pressed="${on}">
          <span class="rt-themes__swatch" aria-hidden="true">
            <span style="background:${E(background)}"></span><span style="background:${E(accent)}"></span><span style="background:${E(ink)}"></span>
          </span>
          <b>${E(name)}</b><small>${E(description)}</small></button>`;
      }).join("") + "</div>";
    el.innerHTML = `<div class="rt-themes">${group("Light presets", LIGHT_THEMES)}
      ${group("Dark presets", DARK_THEMES)}
      ${group("Light and dark themes", THEMES)}
      <p class="rt-f__note">Your choice is saved on this device. Single-mode presets use Strata’s colors in the other mode and return when you switch back.</p></div>`;
  }
  W.StrataThemes = {apply, get, themes: [...THEMES, ...DARK_THEMES, ...LIGHT_THEMES]};
})(window);