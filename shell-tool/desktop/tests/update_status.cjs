// Run with Node. Check the actual header script against simulated deployments.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "../../../ui-patch/richtext-turbo.js"), "utf8");
const oldBuild = {ui: "a".repeat(64), host: "b".repeat(64)};
const updatedBuild = {ui: "c".repeat(64), host: "d".repeat(64)};

async function status({loaded, served, expected, host, problems = [], clicked = false}) {
  const label = {}, events = {};
  const button = {
    classList: {toggle() {}},
    querySelector: () => label,
    addEventListener(name, handler) { events[name] = handler; },
  };
  const unload = {textContent: "Unload", getAttribute: () => null, before() {}};
  const W = {
    StrataHostBase: "http://127.0.0.1:8092", StrataLoadedBuild: loaded,
    document: {querySelectorAll: () => [unload], createElement: () => button, addEventListener() {}},
    setInterval() {},
    async fetch(url) {
      if (url.endsWith("/web/richtext-build.js")) {
        return {ok: !!served, async text() { return `window.StrataLoadedBuild = ${JSON.stringify(served)};\n`; }};
      }
      if (url.endsWith("/health")) return {async json() { return host; }};
      assert.match(url, /\/turbo\/(status|repair)$/);
      return {async json() { return {ok: !problems.length, deployment: expected, problems}; }};
    },
  };
  W.window = W;
  vm.runInNewContext(script, W);
  await new Promise(setImmediate);
  if (clicked) await events.click();
  assert.ok(button.title);
  return label.textContent;
}

async function main() {
  const base = {loaded: updatedBuild, served: updatedBuild, expected: updatedBuild,
    host: {ok: true, host_revision: updatedBuild.host}};
  assert.equal(await status(base), "⚡ Update verified");
  assert.equal(await status({...base, loaded: oldBuild, clicked: true}), "⚡ Refresh Alter");
  assert.equal(await status({...base, host: {ok: true}}), "⚡ Restart terminal host");
  assert.equal(await status({...base, host: {ok: true, host_revision: oldBuild.host}}), "⚡ Restart terminal host");
  assert.equal(await status({...base, loaded: oldBuild, host: {ok: true, host_revision: oldBuild.host}}),
    "⚡ Refresh and restart host");
  assert.equal(await status({...base, served: oldBuild}), "⚡ UI update unverified");
  assert.equal(await status({...base, served: {...updatedBuild, host: oldBuild.host}}), "⚡ UI update unverified");
  assert.equal(await status({...base, served: null}), "⚡ UI update unverified");
  assert.equal(await status({...base, expected: null}), "⚡ Update verified");
  assert.equal(await status({...base, host: null}), "⚡ Terminal host unavailable");
  assert.equal(await status({...base, host: {ok: true, host_revision: null}}), "⚡ Host update unverified");
  assert.equal(await status({...base, problems: ["A tool needs repair"]}), "⚡ Back to Alter");
  console.log("Update status passed for current, stale, and unavailable installations.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
