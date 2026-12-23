// richtext-appearance.js - the Appearance panel (local add-on): fonts for answers, the interface and code.
// The fonts are bundled with Alter (ui-patch/fonts, SIL Open Font License; nothing is loaded from the internet) and the
// browser fetches only the ones in use. Choices are kept per device (a phone can differ from the desktop).
"use strict";
(function (W) {
  const KEY = "strata.look";
  const STACK = {
    sans: ', system-ui, -apple-system, "Segoe UI", "Segoe UI Symbol", "Cambria Math", "Segoe UI Emoji", Roboto, sans-serif',
    serif: ', "Iowan Old Style", Georgia, "Times New Roman", serif',
    mono: ', ui-monospace, "Cascadia Code", Consolas, monospace',
  };
  const ANSWER = [
    ["inter", "Inter", "sans", "Clear and consistent with the interface"],
    ["source-serif-4", "Source Serif 4", "serif", "Warm and editorial; easy on long answers"],
    ["newsreader", "Newsreader", "serif", "Sharper, modern; the classic look Claude used"],
    ["lora", "Lora", "serif", "Softer, with gentle calligraphic curves"],
    ["same", "Same as the interface", "sans", "Answers in the sans-serif font"],
  ];
  const UI = [
    ["plus-jakarta-sans", "Plus Jakarta Sans", "sans", "Clean, slightly geometric; open shapes"],
    ["dm-sans", "DM Sans", "sans", "Low contrast; crisp at small sizes"],
    ["inter", "Inter", "sans", "Neutral and very legible"],
    ["outfit", "Outfit", "sans", "Strata's original font"],
  ];
  const CODE = [
    ["inter", "Inter", "sans", "Matches the interface"],
    ["jetbrains-mono", "JetBrains Mono", "mono", "Tall letters, clear spacing"],
    ["fira-code", "Fira Code", "mono", "Developer look; optional ligatures"],
  ];
  const DEF = {answer: "inter", ui: "inter", code: "inter", liga: false};
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const get = () => { try { return {...DEF, ...JSON.parse(localStorage.getItem(KEY) || "{}")}; } catch (e) { return {...DEF}; } };
  const put = (v) => { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { /* storage blocked */ } };
  const fam = (list, id) => (list.find((x) => x[0] === id) || list[0]);
  const css = (f) => `"${f[1]}"${STACK[f[2]]}`;

  function apply() {
    const v = get(), root = document.documentElement.style;
    const ui = fam(UI, v.ui), code = fam(CODE, v.code);
    root.setProperty("--rt-sans", css(ui));
    root.setProperty("--rt-mono", css(code));
    root.setProperty("--rt-answer", v.answer === "same" ? "var(--rt-sans)" : css(fam(ANSWER, v.answer)));
    root.setProperty("--rt-liga", v.liga && v.code === "fira-code" ? "normal" : "none");
    W.dispatchEvent(new Event("strata:look"));
  }
  apply();

  if (!W.StrataSidebar) return;
  const panel = W.StrataSidebar.register({id: "appearance", icon: "Aa", title: "Appearance", mount(el) {
    el.addEventListener("click", (e) => {
      const b = e.target.closest("[data-look]"); if (!b) return;
      const v = get(); v[b.dataset.look] = b.dataset.val; put(v); apply(); draw();
    });
    el.addEventListener("change", (e) => {
      if (e.target.matches("[data-liga]")) { const v = get(); v.liga = e.target.checked; put(v); apply(); }
      if (e.target.matches("[data-reset]")) { /* not used */ }
    });
    el.addEventListener("click", (e) => { if (e.target.closest("[data-look-reset]")) { put({...DEF}); apply(); draw(); } });
  }, show: () => draw()});

  function group(title, key, list, sample) {
    const v = get();
    return `<div class="rt-sb__sec">${title}</div><div class="rt-look__grid">` + list.map((f) => {
      const on = v[key] === f[0];
      const face = f[0] === "same" ? "var(--rt-sans)" : css(f);
      return `<button type="button" class="rt-look__card${on ? " rt-look__card--on" : ""}" data-look="${key}" data-val="${f[0]}" aria-pressed="${on}">
        <span class="rt-look__sample" style='font-family:${E(face)}'>${E(sample)}</span>
        <b>${E(f[1])}</b><small>${E(f[3])}</small></button>`;
    }).join("") + `</div>`;
  }
  function draw() {
    const el = panel.el; if (!el) return;
    const v = get();
    el.innerHTML = `<div class="rt-look">
      ${group("Answers", "answer", ANSWER, "The quick brown fox — 42% faster, ₹1,250.")}
      ${group("Interface", "ui", UI, "Chat · Code · Settings")}
      ${group("Code", "code", CODE, "if (x != 0) => x >= 1")}
      <label class="rt-f__chk"><input type="checkbox" data-liga ${v.liga ? "checked" : ""} ${v.code === "fira-code" ? "" : "disabled"}> Coding ligatures (Fira Code: != => >= shown as symbols)</label>
      <div class="rt-f__note">Fonts are part of Alter (free, SIL Open Font License) and load from this PC, not the internet. Each device keeps its own choice.</div>
      <button type="button" class="rt-f__btn" data-look-reset>Back to the defaults</button></div>`;
  }
  W.StrataAppearance = {apply, get};
})(window);
