// richtext-notify.js - Alter Remote R4 (local add-on): notifications on this device.
// Every open Strata page polls the PC's event feed (/notify/events) and, while the page is in the background, shows a
// system notification: Qwen needs your OK, a Code task finished, a long answer is ready. On a phone with Strata added to
// the home screen it can also subscribe to real push, which arrives even with the app closed (needs the PC's push
// encryption, see the Devices panel). Notifications never approve anything: tapping one opens Strata.
"use strict";
(function (W) {
  const BASE = () => W.StrataHostBase + "/notify";
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const say = (kind, title, msg) => { if (typeof toast === "function") toast(kind, title, msg || ""); };
  async function api(path, body) {
    const r = await fetch(BASE() + path, body === undefined ? {cache: "no-store"} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const canNotify = "Notification" in W;
  let last = null, pushOn = false;

  async function show(ev) {
    if (!canNotify || Notification.permission !== "granted") return;
    const opts = {body: ev.body, tag: ev.tag, renotify: ev.kind === "approval", icon: "/_app/icon-192.png", data: {url: ev.url || "/"},
                  requireInteraction: !!ev.sticky};
    try {
      const reg = navigator.serviceWorker && await navigator.serviceWorker.getRegistration();
      if (reg) return reg.showNotification(ev.title, opts);
      const n = new Notification(ev.title, opts);
      n.onclick = () => { W.focus(); n.close(); };
    } catch (e) { /* the browser refused: nothing else to do */ }
  }
  async function poll() {
    try {
      const d = await api("/events?since=" + (last ?? 0));
      if (last === null) { last = d.last; return; }               // first look: only what happens from now on
      last = d.last;
      for (const ev of d.events) {
        if (document.hidden && !pushOn) show(ev);                  // with push on, the push service delivers it instead
        else if (!document.hidden && ev.kind === "answer") { /* the answer is on screen already */ }
      }
    } catch (e) { /* the PC is not reachable right now */ }
  }
  setInterval(poll, 5000);
  poll();

  async function pushState() {
    try {
      const reg = navigator.serviceWorker && await navigator.serviceWorker.getRegistration();
      const sub = reg && reg.pushManager && await reg.pushManager.getSubscription();
      pushOn = !!sub;
    } catch (e) { pushOn = false; }
    return pushOn;
  }
  pushState();

  // ------------------------------------------------------------------ the Notifications section of the Devices panel
  let st = null;
  async function section() {
    try { st = await api("/status"); } catch (e) { return `<h4>Notifications</h4><p class="rt-dev__txt">${E(e.message)}</p>`; }
    await pushState();
    const perm = canNotify ? Notification.permission : "unsupported";
    const pushable = "serviceWorker" in navigator && "PushManager" in W && W.isSecureContext;
    const p = st.prefs;
    const box = (k, label) => `<label class="rt-dev__chk"><input type="checkbox" data-nprefs="${k}" ${p[k] ? "checked" : ""}> ${label}</label>`;
    return `<h4>Notifications</h4>
      <div class="rt-dev__txt">${perm === "granted" ? "This device shows Alter notifications." : perm === "denied" ? "Notifications are blocked for this site in this browser's settings." :
        perm === "unsupported" ? "This browser cannot show notifications. On iPhone, add Alter to the Home Screen first." : "Get a notification when Qwen needs you or is done."}</div>
      ${perm !== "granted" && perm !== "denied" && perm !== "unsupported" ? `<button type="button" class="st-btn" data-nact="allow">Turn on notifications here</button>` : ""}
      ${perm === "granted" && pushable ? (pushOn ? `<div class="rt-dev__txt">✓ Push is on: notifications arrive even when the app is closed.</div>` :
        st.push_ready ? `<button type="button" class="st-btn" data-nact="push">Also notify me when the app is closed</button>` :
        `<div class="rt-dev__txt">For notifications while the app is closed, the PC needs its push encryption (${E(st.needs)}).</div>`) : ""}
      <div class="rt-dev__chks">${box("approval", "Qwen needs my OK")} ${box("task", "A Code task finished")} ${box("answer", "A long answer is ready")}</div>
      ${perm === "granted" ? `<button type="button" class="st-btn st-btn--ghost" data-nact="test">Send a test</button>` : ""}
      <div class="rt-dev__txt">${st.devices} device${st.devices === 1 ? "" : "s"} subscribed to push. Tapping a notification only opens Alter; nothing is approved from a notification.</div>`;
  }
  async function act(a, done) {
    try {
      if (a === "allow") {
        const r = await Notification.requestPermission();
        if (r !== "granted") say("warn", "Notifications", "Not allowed in this browser.");
      } else if (a === "push") {
        const reg = await navigator.serviceWorker.getRegistration() || await navigator.serviceWorker.register("/_app/sw.js", {scope: "/"});
        const key = Uint8Array.from(atob(st.vapid.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - st.vapid.length % 4) % 4)), (c) => c.charCodeAt(0));
        const sub = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
        await api("/subscribe", {subscription: sub.toJSON(), device: navigator.userAgent.slice(0, 80)});
        pushOn = true; say("ok", "Push is on", "This device gets Alter notifications even when the app is closed.");
      } else if (a === "test") {
        await api("/test", {}); say("ok", "Test sent", "Switch to another app or tab to see it as a notification.");
      }
    } catch (e) { say("warn", "Notifications", e.message); }
    if (done) done();
  }
  async function setPref(k, v) { try { await api("/prefs", {[k]: v}); } catch (e) { say("warn", "Notifications", e.message); } }
  W.StrataNotify = {section, act, setPref, poll};
})(window);
