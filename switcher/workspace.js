"use strict";

window.AlterLocalWorkspace = true;
window.StrataHostBase = "http://127.0.0.1:8092";

(() => {
  let refreshed = "";
  let checking = false;

  async function refreshEngine() {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const response = await fetch("/api/code-engine", { cache: "no-store" });
      if (!response.ok) return;
      const state = await response.json();
      if (state.busy) return;

      const health = await fetch("/alter/health", { cache: "no-store" });
      if (!health.ok) return;
      const model = await health.json();
      if (!model.loaded) {
        refreshed = "";
        return;
      }
      // A terminal launch can replace a Strata model without a Switcher job.
      const revision = JSON.stringify([state.engine, state.generation, model.model, model.max_context]);
      if (revision === refreshed) return;

      // The installed Strata page owns these controls and their rendering.
      await window.loadHealth?.();
      await window.loadMcp?.();
      refreshed = revision;
    } catch {
      // Engine switches can briefly interrupt requests. Retry on the next poll.
    } finally {
      checking = false;
    }
  }

  window.addEventListener("load", () => {
    refreshEngine();
    window.setInterval(refreshEngine, 2500);
  });
  document.addEventListener("visibilitychange", refreshEngine);
})();
