// phone_drop.js - node phone_drop.js: the page's reply reader (richtext-replies.js) on a connection that breaks all the time, as on a phone that switches apps.
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const words = Array.from({length: 120}, (_, i) => `w${i} `), line = (t) => "data: " + JSON.stringify({choices: [{delta: {content: t}}]});
async function run(name, {drop = () => false, status = 200, gone = false, stopAfter = 0}) {
  const calls = {start: 0, read: 0, stop: 0, seen: 0, direct: 0, broke: 0}, json = (d, s = 200) => new Response(JSON.stringify(d), {status: s});
  const fetch = async (url, o = {}) => {
    const u = String(url);
    if (u.endsWith("/start")) { calls.start++; return json({id: "r1"}); }
    if (u.endsWith("/stop")) { calls.stop++; return json({ok: true}); }
    if (u.endsWith("/seen")) { calls.seen++; return json({ok: true}); }
    if (u.includes("/read")) {
      calls.read++; const from = +new URL(u).searchParams.get("from");
      if (drop(calls.read)) { calls.broke++; throw new TypeError("network error"); }
      if (gone) return json({error: "gone"}, 404);
      if (status !== 200) return json({status, refusal: '{"error":{"message":"no"}}', lines: [], next: 0, done: true});
      const lines = words.slice(from, from + 7).map(line); return json({status: 200, refusal: "", lines, next: from + lines.length, done: from + lines.length >= words.length});
    }
    calls.direct++; return json({});
  };
  const el = () => ({setAttribute() {}, addEventListener() {}, parentNode: {insertBefore() {}}, nextSibling: null, style: {}}), on = {addEventListener() {}, removeEventListener() {}};
  const W = {...on, fetch, StrataHostBase: "http://h", generateReply() {}}, doc = {...on, hidden: false, querySelector: () => el(), createElement: el};
  const quick = (f, ms) => setTimeout(f, ms > 20000 ? ms : Math.min(ms, 3));                             // the pauses between tries, without the waiting
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../../../ui-patch/richtext-replies.js"), "utf8"), {window: W, document: doc, localStorage: {getItem: () => null, setItem() {}}, messages: [{role: "user", text: "q"}], busy: {}, chatId: "c", generateReply() {},
    AbortController, DOMException, Headers, Response, ReadableStream, TextEncoder, URL, setTimeout: quick, clearTimeout, console, encodeURIComponent, JSON, Date, Math, Promise, Object, String, Error});
  const c = new AbortController(); let text = "", error = "", st = 0;
  try {
    const r = await W.fetch("v1/chat/completions", {method: "POST", headers: {}, body: JSON.stringify({messages: [], stream: true}), signal: c.signal}); st = r.status;
    if (r.ok) { const rd = r.body.getReader(), dec = new TextDecoder(); let buf = ""; for (;;) { const {value, done} = await rd.read(); if (done) break; buf += dec.decode(value, {stream: true}); let i; while ((i = buf.indexOf("\n")) >= 0) { text += JSON.parse(buf.slice(5, i)).choices[0].delta.content; buf = buf.slice(i + 1); } if (stopAfter && text.length > stopAfter) c.abort(); } }
  } catch (e) { error = e.name === "AbortError" ? "AbortError" : e.message; }
  return {name, whole: text === words.join(""), st, error, ...calls};
}
(async () => {
  const want = [[await run("steady", {}), (r) => r.whole && !r.broke], [await run("breaks every other time", {drop: (n) => n % 2 === 0}), (r) => r.whole && r.broke > 10], [await run("away for 40 tries", {drop: (n) => n > 3 && n < 44}), (r) => r.whole && r.broke === 40],
    [await run("refused", {status: 400}), (r) => r.st === 400], [await run("the PC was restarted", {gone: true}), (r) => /restarted/.test(r.error)], [await run("Stop", {stopAfter: 50}), (r) => r.error === "AbortError" && r.stop === 1 && !r.whole]];
  let bad = 0; for (const [r, ok] of want) { const good = ok(r) && r.start === 1 && r.direct === 0; bad += !good; console.log(good ? "PASS" : "FAIL", JSON.stringify(r)); }
  process.exit(bad ? 1 : 0);
})();
