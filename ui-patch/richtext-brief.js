// richtext-brief.js - the Morning brief panel (local add-on): holdings that moved, headlines about them, mail that waits. Made by brief.py on this PC.
"use strict";
(function (W) {
  if (!W.StrataSidebar) return;
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const say = (kind, msg) => { if (typeof toast === "function") toast(kind, "Morning brief", msg || ""); };
  async function api(path, body) {
    const r = await fetch(W.StrataHostBase + "/brief" + path, body === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  let st = null, timer = null, shown = "", pick = "", first = true, wasOn = false;
  const panel = W.StrataSidebar.register({id: "brief", icon: "☀", title: "Morning brief", mount(el) {
    el.innerHTML = `<div class="rt-br">
      <div class="rt-f__note">Alter reads the accounts you tick, on this PC, and shows what moved and what waits for you. It only reads: it never clicks, types, trades or opens an email.</div>
      <div class="rt-pv__acts"><button type="button" class="rt-f__btn rt-f__btn--main" data-br="run">Make one now</button><button type="button" class="rt-f__btn rt-pc__stop" data-br="stop" hidden>Stop</button></div>
      <div data-br-now role="status"></div>
      <details class="rt-br__set" data-br-set><summary>What it reads, and when</summary><div data-br-form></div></details>
      <div data-br-pick></div><div data-br-out></div></div>`;
    el.addEventListener("click", onClick); el.addEventListener("change", onChange);
  }, show() { refresh(); }});
  const $ = (s) => panel.el.querySelector(s);
  const when = (t) => new Date(t * 1000).toLocaleString(undefined, {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  const pct = (v) => v == null ? `<td class="rt-br__n">-</td>` : `<td class="rt-br__n rt-br--${v > 0.05 ? "up" : v < -0.05 ? "down" : "flat"}">${v > 0 ? "+" : ""}${v.toFixed(1)}%</td>`;
  const money = (v, cur) => { if (v == null) return "-"; try { return new Intl.NumberFormat(cur === "INR" ? "en-IN" : "en-US", {style: "currency", currency: cur || "USD", maximumFractionDigits: 0}).format(v); } catch (e) { return `${cur} ${Math.round(v).toLocaleString()}`; } };
  const LOGIN = {yes: "", no: " · not signed in", unknown: ""};

  function drawForm() {
    const s = st.settings, c = st.choices;
    const tick = (kind, a) => `<label class="rt-br__tick"><input type="checkbox" data-br-acc="${kind}" value="${E(a.id)}"${s[kind].includes(a.id) ? " checked" : ""}${a.read === "allow" ? "" : " disabled"}> ${E(a.name)}<small>${a.read === "allow" ? LOGIN[a.login] || "" : " · set Read to Always in Computer > Accounts first"}</small></label>`;
    $("[data-br-form]").innerHTML = `<div class="rt-f__lab">Holdings from</div>${c.holdings.map((a) => tick("holdings", a)).join("") || `<div class="rt-f__note">Add a broker or bank in Computer > Accounts first.</div>`}
      <div class="rt-f__lab">Emails that wait for you, from</div>${c.mail.map((a) => tick("mail", a)).join("") || `<div class="rt-f__note">Add Gmail in Computer > Accounts first.</div>`}
      <div class="rt-f__lab">Prices and headlines</div><label class="rt-br__tick"><input type="checkbox" data-br-web${s.web ? " checked" : ""}> Look up my shares at Yahoo Finance<small> · sends the names of your shares there, no amounts</small></label>
      <div class="rt-f__lab">Make it by itself</div><label class="rt-br__tick"><input type="checkbox" data-br-on${s.on ? " checked" : ""}> Every chosen day at <input type="time" class="st-input rt-br__time" data-br-time value="${E(s.time)}" aria-label="Time"></label>
      <div class="rt-br__days">${DAYS.map((d, i) => `<label><input type="checkbox" data-br-day="${i}"${s.days.includes(i) ? " checked" : ""}> ${d}</label>`).join("")}</div>
      <div class="rt-f__note">Your PC has to be on with a model loaded. If it was off or busy at that time, the brief is made up to 4 hours later.</div>`;
  }
  function drawBrief(b) {
    const cur = (h) => h.currency || "USD", act = b.holdings.some((h) => h.market);
    const day = act && b.holdings.find((h) => h.market).market.on;
    $("[data-br-out]").innerHTML = `<div class="rt-br__head"><b>${E(when(b.at))}</b><small>${b.sources.map((s) => `${E(s.name)} ${s.checked ? "✓ checked" : s.done ? "read, not fully checked" : "not read"}`).join(" · ")} · ${Math.round(b.secs)} s${b.stopped ? " · stopped early" : ""}</small></div>
      ${b.problems.length ? `<ul class="rt-br__bad">${b.problems.map((p) => `<li>${E(p)}</li>`).join("")}</ul>` : ""}
      ${b.look.length ? `<h4>Worth a look</h4><ul>${b.look.map((x) => `<li>${E(x)}</li>`).join("")}</ul>` : b.holdings.length || b.sources.some((s) => s.done) ? `<div class="rt-f__note">Nothing stands out.</div>` : ""}
      ${b.mail.length ? `<h4>Emails that may need you</h4><ul class="rt-br__mail">${b.mail.map((m) => `<li><b>${E(m.sender)}</b> · ${E(m.subject)}<small>${E(m.why)}${m.when ? " · " + E(m.when) : ""}</small></li>`).join("")}</ul>` : ""}
      ${b.holdings.length ? `<h4>Holdings</h4>${b.totals.map((t) => `<div class="rt-br__total">${E(t.account)}: <b>${money(t.value, t.currency)}</b>${t.invested ? ` · invested ${money(t.invested, t.currency)} · <span class="rt-br--${t.value >= t.invested ? "up" : "down"}">${t.value >= t.invested ? "+" : ""}${((t.value / t.invested - 1) * 100).toFixed(1)}%</span>` : ""}</div>`).join("")}
        <div class="rt-br__scroll"><table><thead><tr><th>Holding</th><th>Value</th>${act ? "<th>Last day</th><th>Week</th><th>Month</th><th>This year</th>" : ""}</tr></thead><tbody>${[...b.holdings].sort((x, y) => (y.value || 0) - (x.value || 0)).map((h) =>
          `<tr title="${E(h.name)}${h.market ? " · " + E(h.market.trend) : ""}"><td><b>${E(h.symbol || (h.market && h.market.symbol.split(".")[0]) || h.name)}</b>${h.odd ? ` <span title="${E(h.odd)}">⚠</span>` : ""}${h.symbol || h.market ? `<small>${E(h.name)}</small>` : ""}</td><td class="rt-br__n">${money(h.value, cur(h))}</td>${act ? (h.market ? pct(h.market.day) + pct(h.market.week) + pct(h.market.month) + pct(h.market.year) : `<td class="rt-br__n" colspan="4">no market price</td>`) : ""}</tr>`).join("")}</tbody></table></div>
        ${day ? `<small class="rt-f__note">Last trading day: ${E(new Date(day + "T12:00").toLocaleDateString(undefined, {weekday: "short", day: "numeric", month: "short"}))}. Yahoo Finance, can be late.</small>` : ""}` : ""}
      ${b.news.length ? `<h4>Headlines</h4><ul class="rt-br__news">${b.news.map((n) => `<li><a href="${E(n.link)}" target="_blank" rel="noopener noreferrer">${E(n.title)}</a><small>${E(n.share.split(".")[0])} · ${E(n.by)} · ${E(when(n.at))}</small></li>`).join("")}</ul>` : ""}
      <div class="rt-f__note">It describes what happened and does not tell you to buy or sell.</div>
      <div class="rt-pv__acts"><button type="button" class="rt-f__btn" data-br="delete" data-id="${E(b.id)}">Delete this brief</button></div>`;
  }
  async function showOne(id) {
    if (!id) { $("[data-br-out]").innerHTML = st.settings.holdings.length || st.settings.mail.length ? "" : `<div class="rt-f__note">Start with <b>What it reads, and when</b>: tick the accounts for your brief.</div>`; shown = ""; return; }
    if (shown === id) return;
    const b = await api("/one?id=" + encodeURIComponent(id)); shown = id; drawBrief(b);
  }
  async function took(d, form) {
    st = d;
    $('[data-br="run"]').disabled = d.running; $('[data-br="stop"]').hidden = !d.running;
    const now = d.running ? `<span class="rt-int__pill rt-int__pill--wait">${E(d.now || "Working")}…</span>` : d.failed ? `<div class="rt-br__bad">${E(d.failed)}</div>` : "";
    if ($("[data-br-now]").innerHTML !== now) $("[data-br-now]").innerHTML = now;
    if (form || first) { drawForm(); if (first) $("[data-br-set]").open = !d.settings.holdings.length && !d.settings.mail.length; first = false; }
    if (pick && !d.list.includes(pick)) pick = "";
    const list = d.list.length > 1 ? `<label class="rt-f__lab">Brief <select class="rt-f__sel" data-br-list>${d.list.map((i, n) => `<option value="${E(i)}"${i === (pick || d.list[0]) ? " selected" : ""}>${n ? "" : "Latest, "}${E(i.slice(0, 10))} ${E(i.slice(11, 13))}:${E(i.slice(13, 15))}</option>`).join("")}</select></label>` : "";
    const box = $("[data-br-pick]"); if (box.dataset.k !== list) { box.dataset.k = list; box.innerHTML = list; }
    await showOne(pick || d.list[0]);
    W.StrataSidebar.badge("brief", d.running ? 1 : 0);
    if (wasOn && !d.running && !d.failed) say("ok", "Your brief is ready.");
    wasOn = d.running; clearTimeout(timer);
    if (d.running) timer = setTimeout(refresh, 1500); else if (W.StrataSidebar.isOpen("brief")) timer = setTimeout(refresh, 30000);
  }
  async function refresh() { try { await took(await api("/state")); } catch (e) { clearTimeout(timer); timer = setTimeout(refresh, 10000); } }
  const all = (s) => [...panel.el.querySelectorAll(s)];
  async function onChange(e) {
    const t = e.target, body = {};
    if (t.matches("[data-br-list]")) { pick = t.value === st.list[0] ? "" : t.value; return showOne(t.value).catch((x) => say("warn", x.message)); }
    if (t.dataset.brAcc) body[t.dataset.brAcc] = all(`[data-br-acc="${t.dataset.brAcc}"]`).filter((x) => x.checked).map((x) => x.value);
    else if (t.matches("[data-br-web]")) body.web = t.checked;
    else if (t.matches("[data-br-on]")) body.on = t.checked;
    else if (t.matches("[data-br-time]")) { if (!t.value) return; body.time = t.value; }
    else if (t.dataset.brDay) body.days = all("[data-br-day]").filter((x) => x.checked).map((x) => +x.dataset.brDay);
    else return;
    try { await took(await api("/settings", body)); } catch (err) { say("warn", err.message); await refresh(); drawForm(); }
  }
  async function onClick(e) {
    const b = e.target.closest("[data-br]"); if (!b) return;
    try {
      if (b.dataset.br === "delete") { if (!W.confirm("Delete this brief? It cannot be brought back.")) return; shown = ""; pick = ""; return await took(await api("/delete", {id: b.dataset.id})); }
      await took(await api("/" + b.dataset.br, {}));
    } catch (err) { say("warn", err.message); }
  }
  W.StrataBrief = {refresh};
})(window);
