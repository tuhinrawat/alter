// richtext-remote.js - the Devices panel (Alter Remote): use Alter from your phone or another laptop.
// It walks through the one-time setup (Tailscale on this PC and on the other device, same account), turns remote access
// on or off, and shows your private address. Only your own Tailscale login gets in; nothing is on the public internet.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const BASE = () => W.StrataHostBase;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const say = (kind, title, msg) => { if (typeof toast === "function") toast(kind, title, msg || ""); };
  async function api(path, body) {
    const r = await fetch(BASE() + "/remote" + path, body === undefined ? {cache: "no-store"} :
      {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(d.error || `HTTP ${r.status}`); e.data = d; throw e; }
    return d;
  }
  const remoteHere = !(window.AlterLocalWorkspace || location.port === "8080" && /^(127\.0\.0\.1|localhost)$/.test(location.hostname));
  let st = null, busy = false, approveUrl = null;

  const panel = W.StrataSidebar.register({id: "devices", icon: "📱", title: "Devices", mount(el) {
    el.addEventListener("click", onClick);
    el.addEventListener("change", (e) => {
      const k = e.target.dataset && e.target.dataset.nprefs;
      if (k && W.StrataNotify) W.StrataNotify.setPref(k, e.target.checked);
    });
  }, show: () => refresh()});

  async function refresh() {
    try { st = await api("/status"); } catch (e) { st = {error: e.message}; }
    draw();
  }
  const step = (n, done, title, body) => `<div class="rt-dev__step${done ? " rt-dev__step--done" : ""}">
    <span class="rt-dev__n">${done ? "✓" : n}</span><div><b>${title}</b>${body ? `<div class="rt-dev__txt">${body}</div>` : ""}</div></div>`;

  function draw() {
    const el = panel.el; if (!el) return;
    if (!st) { el.innerHTML = `<div class="rt-sb__empty">Loading…</div>`; return; }
    if (st.error) { el.innerHTML = `<div class="rt-sb__empty">${E(st.error)}</div>`; return; }
    const t = st.tailscale || {}, signed = t.state === "Running" && t.login;
    let html = `<div class="rt-dev">`;
    if (remoteHere) html += `<div class="rt-dev__here">You are using Alter remotely${t.dns ? ` through <b>${E(t.dns)}</b>` : ""}. Everything runs on your PC.</div>`;
    if (st.ready) {
      html += `<div class="rt-dev__on"><div class="rt-dev__dot"></div><div><b>Remote access is on</b>
          <div class="rt-dev__txt">Open this address on your phone or laptop (signed in to Tailscale as ${E(t.login)}):</div></div></div>
        <div class="rt-dev__url"><code>${E(st.url)}</code><button type="button" class="st-btn" data-act="copy">Copy</button></div>
        <div class="rt-dev__txt">On a phone: open it in the browser, then <b>Add to Home Screen</b> to use Alter like an app.
          Your chats, Code mode sessions and approvals are the same on every device.</div>
        <h4>Who can get in</h4><ul class="rt-dev__list">${st.allowed.map((l) => `<li>${E(l)}</li>`).join("")}</ul>
        <h4>Your devices on Tailscale</h4><ul class="rt-dev__list">${(t.devices || []).map((d) => `<li><span class="rt-dev__st${d.online ? " rt-dev__st--on" : ""}"></span>${E(d.name)} <small>${E(d.os || "")}${d.online ? " · online" : ""}</small></li>`).join("") || "<li>No other devices yet</li>"}</ul>
        ${remoteHere ? "" : `<button type="button" class="st-btn st-btn--ghost" data-act="off">Turn off remote access</button>`}`;
    } else {
      html += `<p class="rt-dev__txt">Use Alter from your phone or another laptop. It stays private: it uses
        <a href="https://tailscale.com" target="_blank" rel="noopener">Tailscale</a> (free), a network only between your own
        devices, so nothing is opened on your router and nothing is on the public internet.</p>`;
      html += step(1, t.installed, "Tailscale on this PC", t.installed ? "Installed." : `Install it from <a href="https://tailscale.com/download/windows" target="_blank" rel="noopener">tailscale.com/download</a>.`);
      html += step(2, signed, "Sign in to Tailscale on this PC", signed ? `Signed in as ${E(t.login)}.` :
        "Click the Tailscale icon in the taskbar (bottom right, maybe under ^) and choose <b>Log in</b>. Use any Google, Microsoft or GitHub account.");
      html += step(3, false, "Tailscale on your phone or laptop",
        `Install the Tailscale app (<a href="https://tailscale.com/download" target="_blank" rel="noopener">App Store, Google Play, Mac, Windows</a>) and sign in with the <b>same account</b>.`);
      html += step(4, st.enabled && st.ready, "Turn on remote access", !signed ? "After step 2." : approveUrl ?
        `<div class="rt-dev__approve"><span>Tailscale needs your one-time OK to share Alter with your own devices (it turns on
          <b>Serve</b> and <b>HTTPS certificates</b> for your tailnet; nothing becomes public).</span>
          <a class="st-btn" href="${E(approveUrl)}" target="_blank" rel="noopener">1. Approve in Tailscale</a>
          <button type="button" class="st-btn" data-act="on" ${busy ? "disabled" : ""}>${busy ? "Turning on…" : "2. I approved it: turn on"}</button></div>` :
        `<button type="button" class="st-btn" data-act="on" ${busy ? "disabled" : ""}>${busy ? "Turning on…" : "Turn on"}</button>`);
      html += `<button type="button" class="st-btn st-btn--ghost rt-dev__refresh" data-act="refresh">Check again</button>`;
      if (st.enabled && !st.ready) html += `<p class="rt-dev__warn">Remote access is switched on, but ${!signed ? "Tailscale is not signed in" : !st.serve.on ? "Tailscale is not publishing it" : "the gateway is not running"}. Click Turn on again.</p>`;
    }
    el.innerHTML = html + `<div class="rt-dev__notify"></div></div>`;
    fillNotify();
  }
  async function fillNotify() {
    const box = panel.el && panel.el.querySelector(".rt-dev__notify");
    if (box && W.StrataNotify) box.innerHTML = await W.StrataNotify.section();
  }

  async function onClick(e) {
    const n = e.target.closest("[data-nact]");
    if (n && W.StrataNotify) return W.StrataNotify.act(n.dataset.nact, fillNotify);
    const a = e.target.closest("[data-act]"); if (!a) return;
    const act = a.dataset.act;
    if (act === "refresh") return refresh();
    if (act === "copy") { try { await navigator.clipboard.writeText(st.url); say("ok", "Copied", st.url); } catch (err) { say("warn", "Copy", st.url); } return; }
    if (act === "on") {
      busy = true; draw();
      try { st = await api("/enable", {}); approveUrl = null; say("ok", "Remote access is on", st.url); }
      catch (err) {
        if (err.data && err.data.approve_url) { approveUrl = err.data.approve_url; say("warn", "One step in Tailscale", "Approve it on the Tailscale page, then click the second button."); }
        else say("warn", "Could not turn it on", err.message + (err.data && err.data.hint ? " " + err.data.hint : ""));
      }
      busy = false; return refresh();
    }
    if (act === "off") {
      if (!confirm("Turn off remote access? Your phone and other devices will no longer reach Alter.")) return;
      try { await api("/disable", {}); say("ok", "Remote access is off", ""); } catch (err) { say("warn", "Could not turn it off", err.message); }
      return refresh();
    }
  }
  W.StrataRemote = {refresh};
})(window);
