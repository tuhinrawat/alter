// richtext-replies.js - the PC runs the reply (replies.py), this page only watches it (local add-on). Another app on the phone, a lost connection or a
// closed page no longer ends the work: the page goes on reading where it was. Also the "Keep going" switch at the message box.
"use strict";
(function (W) {
  if (typeof generateReply !== "function" || typeof messages === "undefined" || !W.StrataHostBase) return;
  const real = W.fetch.bind(W), base = () => W.StrataHostBase + "/replies";
  const post = (path, body) => real(base() + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const GOAL = "alter.keepGoing", goal = () => { try { return localStorage.getItem(GOAL) !== "0"; } catch (e) { return true; } };
  const chatNow = () => (typeof chatId !== "undefined" && chatId ? String(chatId) : "");
  let attach = "", away = null;
  // a pause that ends early when the page or the connection comes back
  const rest = (ms) => new Promise((ok) => { const end = () => { clearTimeout(t); for (const [o, e] of on) o.removeEventListener(e, end); ok(); }, on = [[document, "visibilitychange"], [W, "online"], [W, "pageshow"]], t = setTimeout(end, ms); for (const [o, e] of on) o.addEventListener(e, end); });
  function note(text) {
    if (!away) { away = document.createElement("div"); away.className = "rt-away"; away.setAttribute("role", "status"); const c = document.querySelector(".st-composer") || document.querySelector("form"); if (c) c.parentNode.insertBefore(away, c); }
    away.hidden = !text; away.textContent = text || "";
  }
  // reads the events of a reply, as often as it takes; gives up only when the PC says that the reply is gone
  async function* events(id, signal) {
    let n = 0, lost = 0;
    for (;;) {
      if (signal && signal.aborted) return;
      let d;
      try {
        const cut = new AbortController(), t = setTimeout(() => cut.abort(), 45000), stop = () => cut.abort(); if (signal) signal.addEventListener("abort", stop);
        try {
          const r = await real(`${base()}/read?id=${id}&from=${n}`, {cache: "no-store", signal: cut.signal});
          if (r.status === 404) throw Object.assign(new Error("Alter was restarted, so this reply is gone. Send it again."), {gone: true});
          if (!r.ok) throw new Error("HTTP " + r.status);
          d = await r.json();
        } finally { clearTimeout(t); if (signal) signal.removeEventListener("abort", stop); }
      } catch (e) {
        if (signal && signal.aborted) return;
        if (e.gone) throw e;
        if (++lost > 2) note("Connection lost. The work goes on at your PC; this page catches up by itself.");
        await rest(Math.min(800 * lost, 5000)); continue;
      }
      lost = 0; note(""); n = d.next; yield d; if (d.done || (d.status && d.status !== 200)) return;
    }
  }
  W.fetch = function (url, o) {
    if (!(busy && typeof url === "string" && /(^|\/)v1\/chat\/completions$/.test(url) && o && typeof o.body === "string" && /"stream":true/.test(o.body))) return real(url, o);
    return viaHost(url, o);
  };
  async function viaHost(url, o) {
    let id = attach; attach = "";
    if (!id) {
      const user = [...messages].reverse().find((m) => m.role === "user"), key = new Headers(o.headers || {}).get("Authorization") || "";
      try {
        const r = await post("/start", {chat: chatNow(), user: user ? user.text || "" : "", body: JSON.parse(o.body), key, goal: goal()});
        if (!r.ok) throw new Error("HTTP " + r.status);
        id = (await r.json()).id;
      } catch (e) { return real(url, o); }                                  // Alter's host is not there: as it always was
    }
    const it = events(id, o.signal), abort = () => post("/stop", {id}).catch(() => {}), enc = new TextEncoder();
    if (o.signal) { if (o.signal.aborted) abort(); else o.signal.addEventListener("abort", abort, {once: true}); }
    const gone = () => new DOMException("stopped", "AbortError");
    let first; do { first = await it.next(); } while (!first.done && !first.value.status);
    if (first.done && o.signal && o.signal.aborted) throw gone();
    if (first.value && first.value.status !== 200) { post("/seen", {id}).catch(() => {}); return new Response(first.value.refusal || "{}", {status: first.value.status, headers: {"Content-Type": "application/json"}}); }
    const lines = (d) => d && d.lines.length ? enc.encode(d.lines.join("\n") + "\n") : null;
    return new Response(new ReadableStream({
      start(c) { const x = lines(first.value); if (x) c.enqueue(x); },
      async pull(c) {
        try {
          for (;;) {
            const x = await it.next();
            if (o.signal && o.signal.aborted) return c.error(gone());
            if (x.done) { note(""); post("/seen", {id}).catch(() => {}); return c.close(); }
            const b = lines(x.value); if (b) return c.enqueue(b);
          }
        } catch (e) { note(""); c.error(e); }
      }, cancel: abort}), {status: 200, headers: {"Content-Type": "text/event-stream"}});
  }
  // a page that was closed, or another device: show the reply that went on without it
  let looking = false;
  async function catchUp(mine) {
    if (looking || busy || document.hidden || !chatNow()) return;
    looking = true;
    try {
      const d = await (await real(`${base()}/open?chat=${encodeURIComponent(chatNow())}${mine ? "&mine=1" : ""}`, {cache: "no-store"})).json(), r = d.reply;
      if (!r || busy) return;
      let last = messages[messages.length - 1];
      if (last && last.role === "assistant" && (last.error || !last.text || !r.done)) { const u = messages[messages.length - 2]; if (u && u.role === "user" && (u.text || "") === r.user) { messages.pop(); last = u; } }
      if (last && last.role === "assistant") {
        const u = messages[messages.length - 2];
        if (u && (u.text || "") === r.user) { post("/seen", {id: r.id}); return; }       // it is here already, complete
        last = null;
      }
      if (!last || last.role !== "user" || (last.text || "") !== r.user) messages.push({role: "user", text: r.user, images: [], files: [], time: Date.now()});       // the page was closed before it was saved
      const m = messages[messages.length - 1]; if (m.lessons === undefined) m.lessons = "";
      attach = r.id; await W.generateReply({user: m});
    } catch (e) { /* the PC is not reachable now; tried again when the page comes back */ } finally { looking = false; attach = ""; }
  }
  let first = true;
  const soon = () => { const mine = first; first = false; setTimeout(() => catchUp(mine), 600); };
  W.addEventListener("load", () => setTimeout(soon, 900)); document.addEventListener("visibilitychange", () => { if (!document.hidden) soon(); }); W.addEventListener("pageshow", (e) => { if (e.persisted) soon(); });
  // ---- the switch
  const spot = document.querySelector("#composer") || document.querySelector(".st-composer");
  if (spot) {
    const b = document.createElement("button"); b.type = "button"; b.className = "rt-goal rt-sw"; b.setAttribute("role", "switch"); b.title = "When a job is not finished, Alter goes on by itself with another approach, until it is done, needs you, or you press Stop";
    const draw = () => { b.setAttribute("aria-checked", String(goal())); b.innerHTML = '<span class="rt-sw__track" aria-hidden="true"></span><span class="rt-sw__label">Keep going</span>'; };
    b.addEventListener("click", () => { try { localStorage.setItem(GOAL, goal() ? "0" : "1"); } catch (e) { /* storage blocked */ } draw(); }); draw(); spot.parentNode.insertBefore(b, spot.nextSibling);
  }
  W.StrataReplies = {catchUp};
})(window);
