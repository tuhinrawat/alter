// richtext-sync.js - Alter Remote R2: your chats live on the PC, so the desktop, your phone and a laptop see the same ones.
// Loaded BEFORE chats-ui.js. It wraps Strata's chat store (IndexedDB in this browser): reads merge the PC's copy
// (<Alter>\chats, through the terminal host) with this browser's, newest wins; writes go to both; a delete leaves a
// tombstone so other devices delete it too. Every few seconds (and when the page comes back into view) it picks up chats
// changed on another device; the open chat is refreshed when Qwen is not answering here.
// Without the PC (offline), the browser copy keeps working and is uploaded next time.
"use strict";
(function (W) {
  if (!W.StrataChatStore || W.StrataChatStore.__synced) return;
  const local = W.AlterLocalWorkspace || location.port === "8080" && /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  W.StrataHostBase = W.StrataHostBase || (local ? "http://127.0.0.1:8092" : location.origin + "/th");
  const BASE = W.StrataHostBase + "/chats";
  // Remote pages report their script errors and which add-ons started to the PC's log (a phone has no console to read)
  if (!local) {
    const report = (o) => { try { fetch(W.StrataHostBase + "/clientlog", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...o, ua: navigator.userAgent.slice(0, 120), w: innerWidth})}); } catch (e) {} };
    W.addEventListener("error", (e) => report({kind: "error", msg: String(e.message), src: String(e.filename || "").split("/").pop(), line: e.lineno, col: e.colno}));
    W.addEventListener("unhandledrejection", (e) => report({kind: "rejection", msg: String(e.reason && (e.reason.stack || e.reason.message) || e.reason).slice(0, 600)}));
    W.addEventListener("load", () => setTimeout(() => report({kind: "loaded", addons: ["StrataSidebar", "StrataCode", "StrataMobile", "StrataNotify",
      "StrataIntegrations", "StrataRemote", "StrataFiles"].filter((k) => W[k]).join(","), pill: (document.getElementById("pill-text") || {}).textContent}), 6000));
  }
  async function get(path) {
    const r = await fetch(BASE + path, {cache: "no-store"});
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }
  function post(path, body) {
    return fetch(BASE + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})
      .then((r) => r.json()).catch(() => null);
  }
  // the chat list is what syncs: switch it on once (Chat settings can switch it off again)
  try {
    if (!localStorage.getItem("strata.sync.listOn")) {
      const s = JSON.parse(localStorage.getItem("strata.sampling") || "{}");
      s.chatList = true;
      localStorage.setItem("strata.sampling", JSON.stringify(s));
      localStorage.setItem("strata.sync.listOn", "1");
    }
  } catch (e) { /* storage blocked: the list setting stays as it is */ }

  let lastSeen = 0;
  const seen = (t) => { if (t > lastSeen) lastSeen = t; };
  const orig = W.StrataChatStore.createChatStore;
  W.StrataChatStore.createChatStore = function (opts) {
    const st = orig(opts);
    const pending = new Map();
    let timer = null;
    const flush = () => { for (const [id, c] of pending) { pending.delete(id); post("/put", {chat: c}).then((r) => r && seen(r.time || 0)); } };
    async function put(c) {
      // Strata 0.2.42 waits for the IndexedDB write and can reject a stale tab's update.
      // Older stores return undefined after queuing the write.
      if (await st.put(c) === false) return false;
      pending.set(c.id, c);
      clearTimeout(timer);
      timer = setTimeout(flush, 1200);
      return true;
    }
    async function remove(id) {
      if (await st.remove(id) === false) return false;
      pending.delete(id);
      post("/delete", {id, time: Date.now()});
      return true;
    }
    async function all() {
      const mine = await st.all();
      let srv;
      try { srv = (await get("/list")).chats || {}; } catch (e) { return mine; }          // the PC is not reachable: this browser only
      const byId = new Map(mine.map((c) => [c.id, c]));
      for (const [id, meta] of Object.entries(srv)) {
        seen(meta.time || 0);
        const have = byId.get(id);
        if (meta.deleted) { if (have && (have.time || 0) <= meta.time) { st.remove(id); byId.delete(id); } continue; }
        if (!have || (have.time || 0) < meta.time) {
          try { const c = await get("/get?id=" + encodeURIComponent(id)); st.put(c); byId.set(id, c); } catch (e) { /* keep ours */ }
        }
      }
      for (const c of byId.values()) {                                   // this browser's newer or unknown chats go to the PC
        const m = srv[c.id];
        if (!m || (!m.deleted && (m.time || 0) < (c.time || 0))) post("/put", {chat: c});
      }
      return [...byId.values()];
    }
    return {start: st.start, all, put, remove, get usable() { return st.usable; }};
  };
  W.StrataChatStore.__synced = true;

  // ------------------------------------------------------------------ live: changes made on another device
  const g = (name) => { try { return (0, eval)(name); } catch (e) { return undefined; } };     // chats-ui.js / app.js globals
  let polling = false;
  async function poll() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const d = await get("/list?since=" + lastSeen);
      const list = g("chats"), open = g("chat"), busy = g("busy");
      if (!Array.isArray(list)) return;
      let changed = false, reopen = null;
      for (const [id, meta] of Object.entries(d.chats || {})) {
        seen(meta.time || 0);
        const i = list.findIndex((c) => c.id === id);
        const have = i >= 0 ? list[i] : null;
        if (meta.deleted) {
          if (have && have !== open && (have.time || 0) <= meta.time) { list.splice(i, 1); changed = true; }
          continue;
        }
        if (have && (have.time || 0) >= meta.time) continue;              // our own write, or older
        if (have === open && busy) continue;                               // never replace the chat Qwen is answering in
        const c = await get("/get?id=" + encodeURIComponent(id));
        if (have) {
          if (have === open) reopen = c;
          list[i] = c;
        } else list.push(c);
        changed = true;
      }
      if (reopen && typeof g("showChat") === "function") g("showChat")(reopen);
      else if (changed && typeof g("renderSidebar") === "function") g("renderSidebar")();
    } catch (e) { /* offline for now */ }
    finally { polling = false; }
  }
  setInterval(poll, 5000);
  // Strata's chat-list footer says the chats are "kept in this browser": with sync they are on your PC as well
  setInterval(() => {
    for (const el of document.querySelectorAll("#sidebar *")) {
      if (el.children.length === 0 && /kept in this browser/.test(el.textContent)) el.textContent = el.textContent.replace(/kept in this browser/, "synced with your PC");
    }
  }, 1500);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  W.StrataSync = {poll, get lastSeen() { return lastSeen; }};
})(window);
