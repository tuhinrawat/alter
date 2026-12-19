// richtext-chatsettings.js - Chat settings live in the right sidebar (local add-on), not behind a button in the message box.
// Strata's own settings controls (thinking, temperature, tools, saved chats ...) are moved into a sidebar panel as they are,
// so they keep working exactly as before; the panel refreshes them each time it opens, and Apply saves as always.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const drawer = document.getElementById("drawer");
  if (!drawer) return;
  const call = (name) => { try { const f = (0, eval)(name); if (typeof f === "function") f(); } catch (e) { /* not in this Strata version */ } };
  const panel = W.StrataSidebar.register({id: "chatsettings", icon: "⚙", title: "Chat settings", mount(el) {
    const wrap = document.createElement("div");
    wrap.className = "rt-cs";
    for (const child of [...drawer.children]) {
      if (child.classList.contains("st-drawer__head")) continue;     // the panel has its own title and close button
      wrap.append(child);
    }
    el.append(wrap);
    // Apply must never save controls that were not filled from your settings (sliders sit at their middle until then)
    wrap.addEventListener("click", (e) => {
      if (e.target.closest("#s-apply") && !loaded) { e.stopImmediatePropagation(); e.preventDefault(); fill(); }
    }, true);
  }, show() { fill(); }});
  let loaded = false;
  function fill() { call("loadDrawer"); call("loadShared"); call("loadMcp"); loaded = true; }
  setTimeout(fill, 0);                                   // filled from the start, not only when the panel first opens

  // the old way in: the message box button and the drawer itself go; anything that opened the drawer opens the panel
  drawer.hidden = true;
  const btn = document.getElementById("sampling-btn");
  if (btn) { btn.hidden = true; btn.classList.add("rt-cs__gone"); }
  try {
    const orig = (0, eval)("openDrawer");
    W.openDrawer = function (open) {
      const scrim = document.getElementById("scrim");
      if (scrim) scrim.hidden = true;
      if (open) W.StrataSidebar.show("chatsettings"); else if (W.StrataSidebar.isOpen("chatsettings")) W.StrataSidebar.hide();
      return undefined;
    };
    W.openDrawer.original = orig;
  } catch (e) { /* openDrawer not found: the button is gone anyway */ }
  W.StrataChatSettings = {panel};
})(window);
