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
    const message = busy?.msg;
    let id = attach; attach = "";
    if (!id) {
      const user = [...messages].reverse().find((m) => m.role === "user"), key = new Headers(o.headers || {}).get("Authorization") || "";
      try {
        const chat = chatNow(), visualiser = W.AlterModelVisualiser;
        const r = await post("/start", {chat, user: user ? user.text || "" : "", body: JSON.parse(o.body), key, goal: goal(),
          visualise: !!visualiser, capture_payloads: visualiser?.capture() === true});
        if (!r.ok) throw new Error("HTTP " + r.status);
        const data = await r.json();
        id = data.id;
        try { visualiser?.track(id, data.trace_key, chat); } catch (e) { console.warn("Model Visualiser:", e); }
      } catch (e) { return real(url, o); }                                  // Alter's host is not there: as it always was
    }
    let finished = false;
    const it = events(id, o.signal), enc = new TextEncoder();
    const abort = () => { if (!finished && !W.AlterLettingGo) post("/stop", {id}).catch(() => {}); };
    const acknowledge = () => {
      if (finished) return;
      finished = true;
      o.signal?.removeEventListener("abort", abort);
      post("/seen", {id}).catch(() => {});
    };
    if (o.signal) { if (o.signal.aborted) abort(); else o.signal.addEventListener("abort", abort, {once: true}); }
    const gone = () => new DOMException("stopped", "AbortError");
    let first; do { first = await it.next(); } while (!first.done && !first.value.status);
    if (first.done && o.signal && o.signal.aborted) throw gone();
    if (first.value && first.value.status !== 200) { acknowledge(); return new Response(first.value.refusal || "{}", {status: first.value.status, headers: {"Content-Type": "application/json"}}); }
    function deliver(c, next) {
      const d = next.value;
      if (message && d?.done && Array.isArray(d.files) && d.files.length) message.rtFiles = d.files;
      if (d?.lines.length) c.enqueue(enc.encode(d.lines.join("\n") + "\n"));
      if (d?.done || next.done) {
        note("");
        acknowledge();
        c.close();
      }
      return next.done || d?.done || d?.lines.length;
    }
    return new Response(new ReadableStream({
      start(c) { deliver(c, first); },
      async pull(c) {
        try {
          for (;;) {
            const x = await it.next();
            if (o.signal && o.signal.aborted) return c.error(gone());
            if (deliver(c, x)) return;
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
      if (last && last.role === "assistant" && (last.error || !last.text || !r.done || last.rtLetGo)) { const u = messages[messages.length - 2]; if (u && u.role === "user" && (u.text || "") === r.user) { messages.pop(); last = u; } }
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
  // ---- another chat while one is answering: the page lets go of the reply, which goes on at the PC; coming back to its chat picks it up again
  // (finished or still running). Without Alter's host the page cannot let go, and Strata's "Still writing" stays.
  async function letGo() {
    if (!busy) return true;
    const m = busy.msg;
    if (m) m.rtLetGo = true;
    W.AlterLettingGo = true;
    try { busy.controller.abort(); } catch (e) { /* already ending */ }
    for (let i = 0; i < 60 && busy; i++) await new Promise((ok) => setTimeout(ok, 50));
    W.AlterLettingGo = false;
    if (typeof toast === "function") toast("info", "That chat keeps going", "Its reply goes on at your PC; open the chat again to see it. A message here waits until the PC's model is free.", 7000);
    return !busy;
  }
  for (const name of ["startChat", "openChat"]) {
    const orig = W[name];
    if (typeof orig !== "function") continue;
    W[name] = async function (...args) {
      if (busy && !(await letGo())) return;
      if (W.StrataCode && W.StrataCode.mode && W.StrataCode.mode() === "code") { const c = document.querySelector('.rt-mode [data-mode="chat"]'); if (c) c.click(); }      // a chat is wanted: show Chat, not the Code view
      return orig.apply(this, args);
    };
    if (name === "startChat") {                    // the list's New chat button holds the function itself, and is set up once the chats have loaded
      const fix = () => { const nb = document.getElementById("sidebar-new"); if (nb && nb.onclick === orig) nb.onclick = W.startChat; };
      fix(); setInterval(fix, 1000);
    }
  }
  if (typeof W.showChat === "function") {                                  // a chat is opened: if a reply went on without it, show it
    const orig = W.showChat;
    W.showChat = function (...args) { const r = orig.apply(this, args); setTimeout(() => catchUp(true), 300); return r; };      // this page let go of it: take it back at once
  }
  W.StrataReplies = {catchUp, letGo};
})(window);
