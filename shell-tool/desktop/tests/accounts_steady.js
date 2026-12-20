// accounts_steady.js - paste into the console of Alter's page (or run it there): does the Accounts section keep still while a sign-in window is open?
// The host's answers are replaced by made-up ones in this tab only; no real account is read or changed. Returns what went wrong, [] when nothing did.
window.accountsSteady = async () => {
  const real = window.fetch, wait = (ms) => new Promise((r) => setTimeout(r, ms)), bad = [], groups = ["Mail", "Invest", "Work"];
  const apps = Array.from({length: 90}, (_, i) => ({id: "app" + i, name: "Sample app " + i, group: groups[i % 3], domains: [`app${i}.test`], added: false}));
  const account = (i, more) => ({id: "app" + i, name: "Sample app " + i, url: `https://app${i}.test/`, kind: "", read: "ask", change: "ask", signed_in: 0, used: 0, password: false, can_save_password: true, ...more});
  const d = {accounts: [account(0), account(1)], catalog: apps, log: [], signing: "app0"}; let asked = 0;
  apps[0].added = apps[1].added = true;
  window.fetch = async (u, o) => {
    const p = String(u); if (!p.includes("/computer/accounts")) return real(u, o);
    asked++; const b = o && o.body ? JSON.parse(o.body) : {};
    if (p.endsWith("/add")) { const n = +b.id.slice(3); d.accounts.push(account(n)); apps[n].added = true; }
    if (p.endsWith("/allow")) Object.assign(d.accounts.find((a) => a.id === b.id), b);
    return new Response(JSON.stringify(d), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  const $ = (s) => document.querySelector(s), ticks = async (n) => { const a = asked; for (let i = 0; i < 60 && asked < a + n; i++) await wait(100); await wait(60); if (asked < a + n) bad.push("it stopped looking for the end of the sign-in"); };
  const key = (e, k) => e.dispatchEvent(new InputEvent("input", {bubbles: true}));
  try {
    const box = $("[data-ac]"); box.open = false; await wait(80); box.open = true; await ticks(1);
    const find = $("[data-ac-find]"); find.focus(); find.value = "sample app 1"; key(find); find.setSelectionRange(3, 3); await ticks(1);
    if (document.activeElement !== $("[data-ac-find]")) bad.push("the search box lost the cursor");
    else if ($("[data-ac-find]").selectionStart !== 3) bad.push("the cursor moved inside the search box");
    if ($("[data-ac-find]") !== find) bad.push("the search box was replaced");
    $("[data-ac-find]").value = ""; key($("[data-ac-find]"));
    const g = () => [...document.querySelectorAll("[data-ac-found] details")]; g()[1].open = true; await wait(50);
    const app = g()[1].querySelectorAll("button")[12]; app.scrollIntoView({block: "center"}); app.focus(); const top = app.getBoundingClientRect().top;
    d.accounts[0].used = 1e9 + asked; d.accounts[1].password = true; await ticks(1);                      // something above really changes
    if (!g()[1].open) bad.push("the opened group closed"); if (!app.isConnected) bad.push("the app was replaced under the mouse");
    else { if (document.activeElement !== app) bad.push("the app lost the focus"); const by = Math.round(app.getBoundingClientRect().top - top); if (Math.abs(by) > 2) bad.push(`the list moved by ${by} px`); }
    const sel = () => $('[data-ac-set="read"][data-id="app1"]'); sel().focus(); d.accounts[0].used += 86400 * 40; await ticks(1);
    if (document.activeElement !== sel()) bad.push("the choice lost the focus");
    $('[data-ac-do="ask"][data-id="app1"]') || (d.accounts[1].password = false, await ticks(1)); $('[data-ac-do="ask"][data-id="app1"]').click();
    const user = $(".rt-ac__pw input"); user.focus(); user.value = "someone"; d.accounts[0].used += 86400 * 40; await ticks(1);
    if (!user.isConnected || user.value !== "someone" || document.activeElement !== user) bad.push("the password form was disturbed");
    $('[data-ac-do="cancel"]').click(); await ticks(1);
    const open = g().findIndex((x) => x.open); if (open < 0) g()[1].open = true; await wait(50);
    const add = g().find((x) => x.open).querySelector("button"), id = add.dataset.id; add.click(); await wait(250);
    const row = $(`[data-ac-do="signin"][data-id="${id}"]`), r = row && row.getBoundingClientRect();
    if (!row) bad.push("the added account is not in the list"); else if (r.top < 0 || r.bottom > innerHeight) bad.push("the added account is out of sight");
  } catch (e) { bad.push("stopped: " + e.message); } finally { d.signing = null; await wait(2300); window.fetch = real; }
  return bad;
};
