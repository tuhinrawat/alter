// Run with Node. The model and browser are simulated, with a controllable clock.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const asset = (name) => fs.readFileSync(path.join(__dirname, "../../../ui-patch", name), "utf8");

async function capsule() {
  const timers = [], pill = {dataset: {}}, notice = {hidden: true, textContent: ""};
  const label = {textContent: "Reading prompt", closest: () => pill, after(element) { assert.equal(element, notice); }};
  let live, now = 0, failed = false;
  const W = {
    document: {hidden: false, createElement: () => notice, getElementById: () => null,
      querySelector: () => ({querySelector: (selector) => selector === "#pill-text" ? label : null})},
    Date: {now: () => now}, AbortSignal,
    setTimeout: (callback) => timers.push(callback),
    async fetch(url) { return {ok: true, json: async () => url === "/health" ? {loaded: true} : {live}}; },
    StrataCode: {mode: () => "code", requestFailed: () => failed},
  };
  notice.setAttribute = () => {};
  W.window = W;
  vm.runInNewContext(asset("richtext-header.js"), W);
  async function sample(seconds, value, expected = "") {
    now = seconds * 1000;
    live = value;
    await timers.shift()();
    assert.equal(notice.hidden ? "" : notice.textContent, expected);
    assert.equal(!!label.hidden, !!expected);
  }
  await sample(1, {state: "reading", prompt_read: 100, elapsed_s: 1});
  await sample(41, {state: "reading", prompt_read: 200, elapsed_s: 41});
  await sample(70, {state: "reading", prompt_read: 400, elapsed_s: 70});
  await sample(114, {state: "reading", prompt_read: 400, elapsed_s: 114});
  await sample(115, {state: "reading", prompt_read: 400, elapsed_s: 115}, "No progress reported");
  await sample(116, {state: "reading", prompt_read: 500, elapsed_s: 116});
  await sample(117, {state: "reading", prompt_read: 500, elapsed_s: 1});
  await sample(120, {state: "reading", generated: 0, elapsed_s: 4});
  await sample(162, {state: "reading", generated: 0, elapsed_s: 46}, "No progress reported");
  failed = true;
  await sample(163, {state: "reading", generated: 0, elapsed_s: 47}, "Request failed");
  await sample(164, {state: "generating", generated: 25, elapsed_s: 2});
  await sample(165, {state: "idle", phase: "prefill", queued: 0}, "Request failed");
  failed = false;
  await sample(166, {state: "idle", phase: "prefill", queued: 0});
  await sample(167, {state: "error", phase: "prefill"}, "Request failed");
}

function chatRestore() {
  const code = asset("richtext-live.js");
  let sent = 0, touched = 0;
  const draft = {value: "My original draft", focus() {}, setSelectionRange() {}, dispatchEvent: () => touched++,
    setRangeText(text, start, end) { this.value = this.value.slice(0, start) + text + this.value.slice(end); }};
  const user = {role: "user", text: "Read the reorder floor.", files: [], images: []};
  const failed = {role: "assistant", error: "HTTP 503", text: ""};
  const messages = [user, failed];
  const document = {querySelector: () => draft, createElement: () => ({dataset: {}, addEventListener(_, click) { this.click = click; }})};
  const source = code.slice(code.indexOf("  function requestError("), code.indexOf("  if (typeof updateAssistant"));
  const bind = new Function("W", "messages", "document", "Event", "fetch", source + "\nreturn {restoreChatButton, chatRequestFailed};");
  const ui = bind({}, messages, document, Event, () => sent++);
  const bubble = {button: null, querySelector: () => null, append(b) { this.button = b; }};
  assert.equal(ui.chatRequestFailed(), true);
  ui.restoreChatButton(bubble, failed, false);
  assert.equal(bubble.button.textContent, "Restore prompt");
  bubble.button.click();
  bubble.button.click();
  assert.equal(draft.value, "My original draft\n\nRead the reorder floor.");
  assert.equal(touched, 1);
  assert.equal(sent, 0);
  bubble.button = null;
  for (const fields of [{tools: [{}]}, {reasoning: "some output"}, {text: "some output"}, {rtLetGo: true}]) {
    const later = {...failed, ...fields};
    messages[1] = later;
    ui.restoreChatButton(bubble, later, false);
    assert.equal(bubble.button, null);
  }
  messages[1] = failed;
  user.files = [{name: "policy.txt"}];
  ui.restoreChatButton(bubble, failed, false);
  assert.equal(bubble.button, null);
}

function codeRestore() {
  const code = asset("richtext-code.js");
  const draw = code.slice(code.indexOf("  function draw(e)"), code.indexOf("  function drawEntries("));
  const action = code.slice(code.indexOf('    else if (e.target.closest("[data-code-restore]")'),
    code.indexOf('    else if (e.target.closest("[data-code-undo]")'));
  const nodes = new Map(), restored = [];
  const document = {createElement: () => ({firstChild: {}, scrollIntoView() {},
    querySelector(selector) { return selector === ".rt-c__bubble" ? this.firstChild : null; }})};
  const fixture = new Function("mode", "nodes", "document", "log", "E", "W", draw +
    "\nreturn {draw, click(e) { if (false) {}\n" + action + "\n}};");
  const panel = fixture("code", nodes, document, {append() {}}, (x) => String(x).replaceAll("<", "&lt;"),
    {StrataRichLive: {restoreDraft: (text) => restored.push(text)}});
  panel.draw({kind: "user", id: "original", text: "Check the reorder floor."});
  panel.draw({kind: "error", id: "early", text: "<model unavailable>", restore_request: "original"});
  panel.draw({kind: "error", id: "late", text: "Tool failed"});
  assert.match(nodes.get("early").innerHTML, /Request failed[\s\S]*&lt;model unavailable>[\s\S]*Restore prompt/);
  assert.doesNotMatch(nodes.get("late").innerHTML, /Restore prompt/);
  assert.deepEqual(restored, []);
  panel.click({target: {closest: () => ({dataset: {codeRestore: "original"}})}});
  assert.deepEqual(restored, ["Check the reorder floor."]);

  const interruption = {kind: "interruption", id: "interrupted-original", status: "open",
    edits: ["<orders>.py"], actions: [{tool: "run_command", action: "python -B -m unittest -v"}]};
  panel.draw(interruption);
  assert.match(nodes.get(interruption.id).innerHTML, /Interrupted[\s\S]*&lt;orders>\.py[\s\S]*Outcome unknown[\s\S]*Resume task/);
  panel.draw({...interruption, status: "resumed"});
  assert.doesNotMatch(nodes.get(interruption.id).innerHTML, /data-code-resume/);
}

async function codeResume() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  async function resumeTask("), code.indexOf("  function addFileReference("));
  const calls = [];
  let done;
  const response = new Promise((resolve) => { done = resolve; });
  const bind = new Function("api", "poll", "say", "let running = false, failedRequest = true, mode = 'code'; " +
    "const project = {root: 'fixture'}, sid = 'session';\n" + source + "\nreturn resumeTask;");
  let polls = 0;
  const resume = bind(async (path, body) => { calls.push([path, body]); return response; },
    () => polls++, (...args) => assert.fail(args.join(" ")));
  const button = {disabled: false, dataset: {codeResume: "interrupted-original"}};
  const first = resume(button);
  await resume(button);
  assert.equal(button.disabled, true);
  assert.deepEqual(calls, [["/agent/resume", {session: "session", project: "fixture", interruption: "interrupted-original"}]]);
  done({ok: true});
  await first;
  assert.equal(polls, 1);
}

async function testFreshness() {
  const code = asset("richtext-code.js");
  const update = code.slice(code.indexOf("  function updateTestFiles("), code.indexOf("  // ------------------------------------------------------------------ steps folded"));
  const rerun = code.slice(code.indexOf("  async function requestTestRerun("), code.indexOf("  async function resumeTask("));
  const button = {disabled: false, dataset: {codeRerun: "test"}};
  const row = {dataset: {vfyFiles: "test"}, querySelector() { return this.innerHTML.includes("data-code-rerun") ? button : null; }};
  const calls = [];
  const fixture = new Function("log", "E", "api", "poll", "say", update + rerun + `
    let running = false, pmode = "ask", mode = "code", project = {root: "fixture"}, sid = "session";
    return {updateTestFiles, rerunTests, plan() { pmode = "plan"; }};
  `);
  const checks = fixture({querySelectorAll: () => [row]}, (s) => String(s).replaceAll("<", "&lt;"),
    async (...args) => calls.push(args), () => {}, (...args) => assert.fail(args.join(" ")));
  const base = {id: "test", paths: ["<policy>.json"], changed: [], during: [], unavailable: []};
  checks.updateTestFiles(base);
  assert.match(row.innerHTML, /Tracked files unchanged/);
  assert.doesNotMatch(row.innerHTML, /Re-run tests/);
  checks.updateTestFiles({...base, changed: base.paths});
  assert.match(row.innerHTML, /Files changed since this test passed[\s\S]*&lt;policy>\.json[\s\S]*Re-run tests/);
  await checks.rerunTests(button);
  assert.deepEqual(calls, [["/agent/project-commands", {session: "session", project: "fixture", id: "rerun", test: "test"}]]);
  checks.plan();
  checks.updateTestFiles(base);
  assert.equal(button.disabled, true);
}

async function testFilesNotice() {
  const code = asset("richtext-files.js");
  const source = code.slice(code.indexOf("  function drawTestNotice("), code.indexOf("  setInterval(refreshTestNotice"));
  const el = {dataset: {}, hidden: true};
  const calls = [];
  const notice = {session: "original", card: "verification", id: "test", title: "<earlier>",
    changed: ["<policy>.json"], during: [], can_run: true, busy: false};
  let value = notice;
  const window = {StrataSidebar: {isOpen: () => true}, StrataCode: {
    openVerification: async (target) => calls.push(["open", target]),
    rerunVerification: async (target) => calls.push(["rerun", target]),
  }};
  const bind = new Function("files", "W", "proj", "api", "E", "document", `
    let testNotice = null, filesRoot = "fixture", pendingNotice = null, noticeRequest = 0;
    ${source}
    return {refreshTestNotice, actOnTestNotice};
  `);
  const panel = bind({el: {querySelector: () => el}}, window, () => ({root: "fixture"}), async (url) => {
    assert.equal(url, "/agent/project-test-notice?project=fixture");
    return {notice: value};
  }, (text) => text.replaceAll("<", "&lt;"), {hidden: false});
  await panel.refreshTestNotice();
  assert.equal(el.hidden, false);
  assert.match(el.innerHTML, /Files changed since this test passed[\s\S]*&lt;policy>\.json[\s\S]*&lt;earlier>[\s\S]*Re-run tests[\s\S]*Open verification/);
  await panel.actOnTestNotice("open");
  await panel.actOnTestNotice("rerun");
  const target = {project: "fixture", session: "original", card: "verification", test: "test"};
  assert.deepEqual(calls, [["open", target], ["rerun", target]]);
  value = {...notice, busy: true};
  await panel.refreshTestNotice();
  assert.match(el.innerHTML, /data-files-verification="rerun" disabled/);
  await panel.actOnTestNotice("rerun");
  assert.equal(calls.length, 2);
  value = null;
  await panel.refreshTestNotice();
  assert.equal(el.hidden, true);
}

async function testOpenVerificationInOwningSession() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  async function requestTestRerun("), code.indexOf("  async function resumeTask("));
  const moves = [], requests = [];
  const card = {focus() { moves.push("focus"); }, scrollIntoView() { moves.push("scroll"); }};
  const bind = new Function("W", "card", "moves", "api", `
    let mode = "chat", running = false, sid = "current", project = {root: "fixture"};
    const nodes = new Map();
    const sameRunTarget = (target) => target.session === sid && mode === "code" && target.project === project.root;
    function setMode(next) { mode = next; moves.push(next); }
    async function loadSession(id) { sid = id; moves.push(id); nodes.set("verification", card); }
    function poll() {}
    ${source}
    return {openVerification, rerunVerification};
  `);
  const navigation = bind({StrataSidebar: {hide: () => moves.push("hide")}}, card, moves,
    async (...args) => requests.push(args));
  const target = {project: "fixture", session: "original", card: "verification", test: "test"};
  await navigation.openVerification(target);
  assert.deepEqual(moves, ["code", "original", "hide", "focus", "scroll"]);
  await navigation.rerunVerification(target);
  assert.deepEqual(requests, [["/agent/project-commands", {project: "fixture", session: "original", id: "rerun", test: "test"}]]);
}

async function testCommitReview() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  const gitReviewDialog"), code.indexOf("  const gitPushDialog"));
  const controls = new Map();
  const dialog = {open: false, setAttribute() {}, showModal() { this.open = true; }, close() { this.open = false; },
    querySelector(selector) {
      if (!controls.has(selector)) controls.set(selector, {value: "", addEventListener(type, action) { this[type] = action; }});
      return controls.get(selector);
    }};
  const bind = new Function("document", "api", "E", "gitDiffHtml", "say", "gitLoad", "rerunVerification", "gitEl", "gitReviewHint", `
    let project = {root: "fixture"}, gitRoot = "fixture", mode = "code";
    const gitSelected = new Set();
    ${source}
    return {open: openGitReview, select: (path) => gitSelected.add(path)};
  `);
  const calls = [];
  const hint = {hidden: true};
  let focused = false;
  const reviewed = {head: "base", ref: "refs/heads/main", tree: "reviewed"};
  const {open, select} = bind({createElement: () => dialog, body: {append() {}}}, async (path, body) => {
    calls.push([path, body]);
    if (path.endsWith("-review")) return {files: body.files, branch: "main", diff: "+new route", review: reviewed,
      evidence: {paths: ["policy.json"], changed: ["policy.json"], during: [], unavailable: []},
      test: {session: "earlier", test: "test", title: "Policy checks", can_run: true}};
    return {ok: true};
  }, (s) => s, (s) => s, () => {}, () => {}, (target) => calls.push(["rerun", target]),
  {querySelector: () => ({focus() { focused = true; }})}, hint);
  await open({});
  assert.equal(dialog.open, false);
  assert.equal(hint.hidden, false);
  assert.equal(focused, true);
  assert.deepEqual(calls, []);
  select("policy.json");
  await open({});
  assert.equal(dialog.open, true);
  assert.match(controls.get(".rt-git-review__files").innerHTML, /policy\.json[\s\S]*Changed since tests passed/);
  assert.equal(controls.get("pre").innerHTML, "+new route");
  assert.deepEqual(calls, [["/agent/git/commit-review", {project: "fixture", files: ["policy.json"]}]]);
  await controls.get("[data-review-rerun]").click();
  assert.equal(dialog.open, false);
  assert.equal(calls.at(-1)[1].session, "earlier");
  await open({});
  controls.get("[name=message]").value = "Update policy";
  await controls.get("form").submit({preventDefault() {}});
  assert.deepEqual(calls.at(-1), ["/agent/git/commit", {project: "fixture", files: ["policy.json"],
    review: reviewed, message: "Update policy"}]);
  assert.equal(dialog.open, false);
}

async function testCommitHistory() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  let commitTestRequest"), code.indexOf("  async function askReview("));
  const log = {innerHTML: ""}, calls = [];
  const bind = new Function("gitEl", "api", "E", "checkBadge", "poll", "gitLoad", "say", `
    const project = {root: "fixture"}, sid = "session";
    let running = false, mode = "code";
    const sameRunTarget = (target) => target.session === sid;
    ${source}
    return {drawCommitHistory, testCommit};
  `);
  const history = bind({querySelector: () => log}, async (...args) => calls.push(args), (s) => String(s),
    (s) => s, () => {}, () => {}, (...args) => assert.fail(args.join(" ")));
  const hash = "a".repeat(40);
  const commit = {hash, short: "aaaaaaaa", subject: "Commit", test: {status: "failed", count: 1, exit: 1, transcript: "t"}};
  history.drawCommitHistory([commit], {id: "recorded-test", command: "python -B -m unittest -v"});
  assert.match(log.innerHTML, /aaaaaaaa[\s\S]*failed[\s\S]*1 test · Exit 1[\s\S]*Test this commit[\s\S]*Download test output/);
  assert.equal(calls.length, 0);
  await history.testCommit({dataset: {gitTestCommit: hash, testRecipe: "recorded-test"}});
  assert.deepEqual(calls, [["/agent/project-commands", {project: "fixture", session: "session", id: "test-commit",
    commit: hash, test: "recorded-test"}]]);
}

async function testPushReview() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  const gitPushDialog"), code.indexOf("  async function gitBranch("));
  const controls = new Map();
  const dialog = {open: false, setAttribute() {}, showModal() { this.open = true; }, close() { this.open = false; },
    querySelector(selector) {
      if (!controls.has(selector)) controls.set(selector, {value: "", replaceChildren() {},
        addEventListener(type, action) { this[type] = action; }});
      return controls.get(selector);
    }};
  const calls = [];
  const bind = new Function("document", "api", "E", "checkBadge", "say", "gitLoad", "Option", `
    const project = {root: "fixture"}, gitRoot = "fixture";
    ${source}
    return openPushReview;
  `);
  const open = bind({createElement: () => dialog, body: {append() {}}}, async (path, body) => {
    calls.push([path, body]);
    if (path.includes("push-targets")) return {remotes: ["origin"], remote: "origin", branch: "main", local_branch: "main"};
    if (path.endsWith("-review")) return {url: "local-remote.git", remote: body.remote, branch: body.branch, local_branch: "main", head: "second",
      token: "reviewed", tip: "old", commits: [{hash: "first", short: "first", subject: "First commit", test: null},
        {hash: "second", short: "second", subject: "Second commit", test: {status: "passed"}}]};
    return {head: "second", remote: "origin", branch: "main"};
  }, (s) => s, (s) => s, () => {}, () => {}, function Option() {});
  await open({});
  assert.equal(dialog.open, true);
  assert.equal(calls.length, 1);
  await controls.get("[data-push-preview]").click();
  assert.equal(calls.length, 2);
  assert.match(controls.get("[data-push-commits]").innerHTML, /First commit[\s\S]*No recorded commit test[\s\S]*Second commit[\s\S]*passed/);
  assert.equal(controls.get("[data-push-destination]").textContent, "local-remote.git · main");
  controls.get("[data-push-branch]").input();
  await controls.get("[data-push-confirm]").click();
  assert.equal(calls.length, 2);
  await controls.get("[data-push-preview]").click();
  await controls.get("[data-push-confirm]").click();
  assert.deepEqual(calls.at(-1), ["/agent/git/push", {project: "fixture", review: {remote: "origin", branch: "main",
    tip: "old", token: "reviewed"}}]);
  assert.equal(dialog.open, false);
}

function testPushHistory() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  function drawPushHistory("), code.indexOf("  async function testCommit("));
  const log = {innerHTML: "", querySelectorAll: () => [{dataset: {pushId: "older"}}]};
  const draw = new Function("gitEl", "E", "checkBadge", `${source}\nreturn drawPushHistory;`)(
    {querySelector: () => log}, (value) => value.replaceAll("<", "&lt;"), (status) => status);
  draw([]);
  assert.match(log.innerHTML, /Recent pushes[\s\S]*Pushes made through Alter appear here/);
  const commit = {hash: "full-hash", short: "short-hash", subject: "<Change", test: {status: "passed", count: 1}};
  const base = {time: 1798023600, remote: "origin", branch: "main", commits: [commit]};
  draw([{...base, id: "newer", status: "unknown"}, {...base, id: "older", status: "pushed"}]);
  assert.match(log.innerHTML, /data-push-id="newer">[\s\S]*origin\/main[\s\S]*Outcome unknown[\s\S]*1 reviewed commit/);
  assert.match(log.innerHTML, /data-push-id="older" open>[\s\S]*Pushed[\s\S]*1 commit[\s\S]*short-hash[\s\S]*&lt;Change[\s\S]*passed · 1 test/);
}

async function testBranchSync() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  function drawGitSync("), code.indexOf("  async function gitLoad("));
  const controls = new Map();
  const row = {querySelector(selector) {
    if (!controls.has(selector)) controls.set(selector, {});
    return controls.get(selector);
  }};
  const calls = [];
  let complete;
  const bind = new Function("gitEl", "api", "gitLoad", "say", `
    let gitRoot = "fixture", gitSync;
    const project = {root: gitRoot}, gitFetches = new Set();
    ${source}
    return {drawGitSync, fetchGit};
  `);
  const {drawGitSync, fetchGit} = bind({querySelector: () => row}, (path, body) => {
    calls.push([path, body]);
    return new Promise((resolve) => { complete = resolve; });
  }, () => { calls.push("refresh"); }, () => {});
  drawGitSync({state: "untracked"});
  const button = controls.get("[data-git-fetch]");
  assert.equal(controls.get("[data-git-sync-status]").textContent, "No remote branch tracked");
  assert.equal(button.hidden, true);
  assert.equal(calls.length, 0);
  drawGitSync({state: "tracked", target: "current", upstream: "origin/main", ahead: 1, behind: 2, last_checked: 1798023600});
  assert.match(controls.get("[data-git-sync-status]").textContent, /origin\/main · 1 ahead · 2 behind/);
  assert.match(controls.get("[data-git-sync-time]").textContent, /Last fetched in Alter/);
  const pending = fetchGit();
  await fetchGit();
  assert.equal(button.disabled, true);
  assert.deepEqual(calls, [["/agent/git/fetch", {project: "fixture", target: "current"}]]);
  complete({ok: true});
  await pending;
  assert.equal(calls.at(-1), "refresh");
}

async function testGitWorkflow() {
  const code = asset("richtext-code.js");
  const source = code.slice(code.indexOf("  const gitWorkflowDialog"), code.indexOf("  const runDialog"));
  const node = () => ({value: "", replaceChildren() {}, addEventListener(event, handler) { this[event] = handler; }});
  const selectors = new Map();
  const form = {...node(), elements: Object.fromEntries(["remote", "branch", "base", "title", "body"].map((key) => [key, node()])),
    querySelector(selector) {
      if (!selectors.has(selector)) selectors.set(selector, node());
      return selectors.get(selector);
    }};
  const dialog = {...node(), open: false, setAttribute() {}, querySelector: (selector) => selector === "form" ? form : node(),
    showModal() { this.open = true; }, close() { this.open = false; }};
  const calls = [];
  const bind = new Function("document", "api", "E", "say", "gitLoad", "gitDiffHtml", "Option", `
    const project = {root: "fixture"}, gitRoot = "fixture", mode = "code", running = false;
    let recentGitPush = null;
    ${source}
    return openGitWorkflow;
  `);
  const open = bind({createElement: (tag) => tag === "dialog" ? dialog : node(), body: {append() {}}}, async (path, body) => {
    calls.push([path, body]);
    if (path.includes("push-targets")) return {remote: "origin", remotes: ["origin"], local_branch: "feature", branch: "feature"};
    if (path.endsWith("incoming-review")) return {upstream: "origin/main", token: "incoming-token", commits: [{short: "old", subject: "Incoming"}],
      clean: true, mode: "fast_forward", summary: "policy.txt", diff: "+New value"};
    if (path.endsWith("incoming-apply")) return {state: "fast_forwarded"};
    if (path.endsWith("pr-review")) return {repository: "test/project", head: "feature", base: "main", tip: "published",
      token: "draft-token", title: "Draft title", body: "Recorded test results"};
    return {url: "https://github.com/test/project/pull/1"};
  }, (value) => value, () => {}, () => {}, (value) => value, function Option() {});
  await open("incoming", {});
  assert.equal(calls.length, 1);
  assert.match(selectors.get("[data-workflow-details]").innerHTML, /Incoming[\s\S]*policy.txt[\s\S]*New value/);
  await form.submit({preventDefault() {}});
  assert.deepEqual(calls.at(-1), ["/agent/git/incoming-apply", {project: "fixture", token: "incoming-token"}]);
  await open("pr", {});
  await form.submit({preventDefault() {}});
  assert.equal(calls.at(-1)[0], "/agent/git/pr-review");
  assert.equal(form.elements.body.value, "Recorded test results");
  form.elements.body.value = "Reviewed test results";
  await form.submit({preventDefault() {}});
  assert.deepEqual(calls.at(-1), ["/agent/git/pr-create", {project: "fixture", remote: "origin", head: "feature", base: "main",
    token: "draft-token", title: "Draft title", body: "Reviewed test results"}]);
  assert.equal(selectors.get('[type="submit"]').hidden, true);
}

capsule().then(async () => {
  chatRestore(); codeRestore(); await codeResume(); await testFreshness();
  await testFilesNotice(); await testOpenVerificationInOwningSession();
  await testCommitReview();
  await testCommitHistory();
  await testPushReview();
  testPushHistory();
  await testBranchSync();
  await testGitWorkflow();
  console.log("Request status, prompt restore, Code resume, verification, and Changes panel workflow checks passed.");
})
  .catch((error) => { console.error(error); process.exitCode = 1; });
