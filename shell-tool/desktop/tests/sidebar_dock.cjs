"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag = "div") {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = {};
    this.placeholders = new Map();
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => classes.add(name)),
      toggle: (name, value) => value ? classes.add(name) : classes.delete(name),
      contains: (name) => classes.has(name)
    };
    this.style = {};
    this.hidden = false;
  }
  setAttribute(key, value) { this.attributes.set(key, String(value)); }
  get parentElement() { return this.parent; }
  getAttribute(key) { return this.attributes.get(key) ?? null; }
  removeAttribute(key) { this.attributes.delete(key); }
  addEventListener(type, callback) { (this.listeners[type] ||= []).push(callback); }
  emit(type, event = {}) { for (const callback of this.listeners[type] || []) callback(event); }
  click() { this.clicks = (this.clicks || 0) + 1; this.emit("click", {target: this}); }
  focus() { this.focused = true; }
  getClientRects() { return this.hidden ? [] : [{}]; }
  _detach() {
    if (!this.parent) return;
    this.parent.children.splice(this.parent.children.indexOf(this), 1);
  }
  insertBefore(child, sibling) {
    if (child === sibling) return;
    child._detach();
    const index = sibling ? this.children.indexOf(sibling) : this.children.length;
    assert(index >= 0);
    this.children.splice(index, 0, child);
    child.parent = this;
  }
  append(...children) { children.forEach((child) => this.insertBefore(child, null)); }
  prepend(child) { this.insertBefore(child, this.children[0]); }
  before(child) { this.parent.insertBefore(child, this); }
  after(child) { this.parent.insertBefore(child, this.parent.children[this.parent.children.indexOf(this) + 1]); }
  closest(selector) {
    for (let node = this; node; node = node.parent) {
      if (selector === node.tag || (selector === "[data-pane]" && node.dataset.pane) ||
          (selector === "[data-dock-mode]" && node.dataset.dockMode)) return node;
    }
    return null;
  }
  set innerHTML(value) {
    this.html = value;
    if (value.includes('data-dock-mode="chat"')) {
      for (const mode of ["chat", "code"]) {
        const b = new Element("button");
        b.dataset.dockMode = mode;
        this.append(b);
      }
    }
  }
  querySelector(selector) {
    if (!this.placeholders.has(selector)) this.placeholders.set(selector, new Element());
    return this.placeholders.get(selector);
  }
}

const source = fs.readFileSync(path.resolve(__dirname, "../../../ui-patch/richtext-sidebar.js"), "utf8");
const start = source.slice(0, source.indexOf("  // ================================================================== Tasks"));
const restore = source.slice(source.indexOf("  const phone ="), source.indexOf("  pollTasks();\n})(window);"));
assert(start.includes("W.StrataSidebar ="));
assert(restore.includes("syncDock();"));

function fixture(initialMode = "chat") {
  const document = new Element();
  document.body = new Element("body");
  document.createElement = (tag) => new Element(tag);
  const main = new Element("main"), sidebar = new Element("aside"), header = new Element("header");
  const history = new Element(), projectHistory = new Element(), tabs = new Element(), sidebarHead = new Element();
  const nativeChat = new Element("button"), nativeCode = new Element("button"), nativeNew = new Element("button");
  const baseChat = new Element("button"), nativeMode = new Element(), toggle = new Element("button");
  baseChat.setAttribute("aria-selected", "false");
  tabs.querySelector = () => baseChat;
  header.querySelector = () => tabs;
  header.append(tabs);
  sidebar.querySelector = (selector) => selector === ".sidebar-head" ? sidebarHead : null;
  sidebarHead.append(toggle, nativeNew);
  sidebar.dataset.open = "true";
  sidebar.append(sidebarHead, history, projectHistory);
  main.append(sidebar);
  const id = {"sidebar": sidebar, "sidebar-new": nativeNew, "sidebar-toggle": toggle};
  const selectors = {"main": main, "header.st-header": header, ".rt-mode": nativeMode,
    '.rt-mode [data-mode="chat"]': nativeChat, '.rt-mode [data-mode="code"]': nativeCode};
  document.getElementById = (key) => id[key] || null;
  document.querySelector = (key) => selectors[key] || null;
  const window = new Element();
  let mode = initialMode, project = {name: "Replenishment policy", root: "F:\\projects\\policy", git: {branch: "main"}};
  let pickCount = 0, narrow = false;
  window.StrataCode = {mode: () => mode, project: () => project, projectDisplayName: (name) => name, pickProject() { pickCount++; }};
  window.matchMedia = () => ({matches: narrow});
  nativeChat.addEventListener("click", () => { mode = "chat"; window.emit("strata:mode"); });
  nativeCode.addEventListener("click", () => { mode = "code"; window.emit("strata:mode"); });
  const storage = new Map([["strata.sidebar.open.code", '"files"']]);
  const localStorage = {getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value)};
  const timers = [];
  const observers = new Map();
  class MutationObserver {
    constructor(callback) { this.callback = callback; }
    observe(node, options) {
      assert.equal(node, sidebar);
      observers.set(options.attributeFilter[0], this.callback);
    }
  }
  vm.runInNewContext(start + restore + "\n})(window);", {window, document, localStorage, MutationObserver, setTimeout: (cb) => timers.push(cb)});
  return {document, sidebar, sidebarHead, main, header, history, projectHistory, nativeNew, baseChat, timers, window, toggle,
    setCollapsed(value) { sidebar.dataset.open = String(!value); observers.get("data-open")(); },
    setHistoryHidden(value) { sidebar.hidden = value; observers.get("hidden")(); },
    setProject(value) { project = value; window.emit("strata:project-info"); },
    setPhone(value) { narrow = value; }, picked: () => pickCount};
}

const f = fixture();
const dock = f.window.StrataSidebar;
const preview = dock.register({id: "preview", title: "Preview", icon: "▣"});
const changes = dock.register({id: "changes", title: "Changes", icon: "⎇"});
const files = dock.register({id: "files", title: "Files", icon: "▦"});
const extras = dock.register({id: "computer", title: "Computer", icon: "⌨"});
const projectStrip = files.button.parent.parent.parent, strip = extras.button.parent.parent.parent;
const projectGroup = projectStrip.children[0], allTools = strip.children.at(-1);
const context = f.sidebar.children[1];
const modeSwitch = f.header.children[0];
const pane = f.main.children[1];

assert(f.sidebar.classList.contains("rt-dock"));
assert.equal(strip.parent, f.sidebar);
assert.equal(f.sidebar.children.at(-1), strip);
assert.equal(f.sidebar.children[0], f.sidebarHead);
assert.equal(projectGroup.open, false);
assert.equal(f.history.parent, f.sidebar);
assert.equal(f.projectHistory.parent, f.sidebar);
assert.equal(modeSwitch.children[0].getAttribute("aria-pressed"), "true");
assert.equal(context.querySelector(".rt-dock__project").hidden, true);
context.querySelector(".rt-dock__new").click();
assert.equal(f.nativeNew.clicks, 1);
assert.deepEqual(projectGroup.children[1].children.map((b) => b.dataset.pane), ["session", "files", "changes", "preview"]);

modeSwitch.emit("click", {target: modeSwitch.children[1]});
assert.equal(f.baseChat.clicks, 1);
assert.equal(modeSwitch.children[1].getAttribute("aria-pressed"), "true");
assert.deepEqual(f.sidebar.children.slice(0, 5), [f.sidebarHead, context, projectStrip, f.history, f.projectHistory]);
assert.equal(projectGroup.open, true);
assert.equal(context.querySelector(".rt-dock__new").hidden, true);
assert.equal(context.querySelector(".rt-dock__project").querySelector("strong").textContent, "Replenishment policy");
context.querySelector(".rt-dock__project").click();
assert.equal(f.picked(), 1);
assert(dock.isOpen("files"));
assert.equal(files.button.getAttribute("aria-pressed"), "true");
f.setCollapsed(true);
assert.equal(f.toggle.getAttribute("aria-label"), "Expand sidebar");
projectStrip.emit("click", {target: changes.button});
assert(dock.isOpen("changes"));
assert.equal(changes.button.getAttribute("aria-label"), "Changes");
f.setCollapsed(false);
assert.equal(f.toggle.getAttribute("aria-label"), "Collapse sidebar");
f.setHistoryHidden(true);
assert.equal(strip.parent, f.main);
assert.equal(projectGroup.parent, strip);
strip.emit("click", {target: files.button});
assert(dock.isOpen("files"));
f.setHistoryHidden(false);
assert.equal(strip.parent, f.sidebar);
assert.equal(projectGroup.parent, projectStrip);

f.setProject({name: "Supply tests", root: "F:\\projects\\supply"});
assert.equal(context.querySelector(".rt-dock__project").querySelector("strong").textContent, "Supply tests");
assert.equal(context.querySelector(".rt-dock__project").querySelector("small").textContent, "Project folder");
f.setProject({name: "Supply tests", root: "F:\\projects\\supply", git: {branch: "fixture"}});
assert.equal(context.querySelector(".rt-dock__project").querySelector("small").textContent, "fixture");
dock.badge("preview", 2);
assert.equal(preview.button.querySelector(".rt-sbstrip__badge").textContent, "2");
strip.emit("click", {target: extras.button});
assert(dock.isOpen("computer"));
assert.equal(allTools.open, true);
assert.equal(files.button.getAttribute("aria-pressed"), null);
pane.querySelector(".rt-sb__x").click();
assert(!dock.isOpen("computer"));
assert.equal(extras.button.focused, true);
assert.equal(projectGroup.children[1].children[0].getAttribute("aria-pressed"), "true");

projectStrip.emit("click", {target: changes.button});
assert(dock.isOpen("changes"));
modeSwitch.emit("click", {target: modeSwitch.children[0]});
assert(!dock.isOpen("changes"));
assert.equal(f.sidebar.children.at(-1), strip);
f.setPhone(true);
modeSwitch.emit("click", {target: modeSwitch.children[1]});
assert(!dock.isOpen("changes"));
projectStrip.emit("click", {target: changes.button});
assert(dock.isOpen("changes")); // the existing phone sheet clicks the same registered button

const late = fixture("code");
late.window.StrataSidebar.register({id: "files", title: "Files", icon: "▦"});
assert(!late.window.StrataSidebar.isOpen("files"));
late.timers.splice(0).forEach((callback) => callback());
assert(late.window.StrataSidebar.isOpen("files"));
const code = fs.readFileSync(path.resolve(__dirname, "../../../ui-patch/richtext-code.js"), "utf8");
const railSource = code.slice(code.indexOf("  function projectDisplayName("), code.indexOf("  async function loadRail("));
const render = new Function("project", "sid", "E", railSource + "\nreturn renderRail;");
const root = "F:\\projects\\alter-changes-c03de34f1a004d83bb82b6f26ddc9a2c";
const projects = [{root, name: root.split("\\").at(-1), git: {branch: "main", changed: 0}, sessions: [{id: "a", title: "New session"}]},
  ...Array.from({length: 5}, (_, index) => ({root: "F:\\recent" + index, name: "Recent " + index, git: {branch: "main", changed: 1}}))];
const rail = render({root}, "a", String)(projects, true);
assert(rail.includes("alter-changes · c03de3"));
assert(rail.includes(root));
assert(rail.includes("Untitled session"));
assert(rail.includes("main · 1 change"));
assert(rail.includes('class="rt-code__olderprojects" open'));
assert(rail.includes("Show 1 more project"));
assert.equal((rail.match(/data-rail=/g) || []).length, projects.length);
const css = fs.readFileSync(path.resolve(__dirname, "../../../ui-patch/richtext.css"), "utf8");
const compactHidden = /\.rt-dock\[data-open="false"\] :is\(([^{}]*)\)\s*\{\s*display: none;\s*\}/.exec(css)?.[1];
assert(compactHidden?.includes(".rt-dock__context"));
assert(compactHidden?.includes(".rt-sbstrip__label"));
assert(compactHidden?.includes(".sidebar-list"));
console.log("Docked navigation checks passed for collapse and expand, compact tool actions, project rows, badges, focus, and the phone menu.");

async function verifyProjectRailClicks() {
  const controller = code.slice(code.indexOf("  async function openProject("), code.indexOf("  // ------------------------------------------------------------------ drawing what the agent does"));
  const make = new Function("api", "railList", "view", "log", "W", "project", "sid", "say", 'CSS', controllerPrefix() + controller +
    "\nreturn {state: () => ({project, sid}), updateRailSession};");
  const other = projects[1];
  const projectsByRoot = new Map([[root, projects[0]], [other.root, {...other, sessions: [{id: "b", title: "Project B session"}]}]]);
  const sidebarList = new Element(), content = new Element(), log = new Element(), events = new Element();
  const sessionLabel = new Element(), sessionRow = new Element("button");
  sessionRow.querySelector = () => sessionLabel;
  sidebarList.querySelector = (selector) => selector === '[data-session="new"]' ? sessionRow : null;
  sidebarList.querySelectorAll = () => [];
  events.dispatchEvent = (event) => events.emit(event.type);
  const calls = [], messages = [];
  let finishCreate, fail = false;
  const api = async (path, payload) => {
    calls.push([path, payload]);
    if (path === "/agent/projects/list") return {projects: [...projectsByRoot.values()]};
    if (path === "/agent/open") return projectsByRoot.get(payload.path);
    if (path === "/agent/session/new") {
      if (fail) throw new Error("Terminal unavailable");
      await new Promise((resolve) => { finishCreate = resolve; });
      const session = {id: "new", title: "New session"};
      projectsByRoot.get(payload.project).sessions.unshift(session);
      return session;
    }
    throw new Error(path);
  };
  const live = make(api, sidebarList, content, log, events, projects[0], "a", (...message) => messages.push(message), {escape: String});
  const action = (selector, dataset) => {
    const button = new Element("button");
    button.dataset = dataset;
    button.closest = (value) => selector === value ? button : null;
    return button;
  };
  const click = (target) => sidebarList.listeners.click[0]({target});
  const create = action("[data-sessionnew]", {sessionnew: root});
  const created = click(create);
  assert.equal(create.disabled, true);
  await click(create);
  assert.deepEqual(calls, [["/agent/session/new", {project: root}]]);
  finishCreate();
  await created;
  assert.equal(create.disabled, false);
  assert.equal(live.state().project.root, root);
  assert.equal(live.state().sid, "new");
  assert.match(sidebarList.html, /data-session="new"[^>]*aria-current="true"/);
  assert.match(sidebarList.html, /Untitled session/);
  live.updateRailSession("new", "New session", false);
  assert.equal(sessionLabel.textContent, "Untitled session");
  live.updateRailSession("new", "New session", true);
  assert.equal(sessionLabel.textContent, "● Untitled session");
  live.updateRailSession("new", "Review reorder floor", false);
  assert.equal(sessionLabel.textContent, "Review reorder floor");
  assert.equal(sessionRow.title, "Review reorder floor");

  await click(action("[data-session]", {root, session: "a"}));
  assert.equal(live.state().sid, "a");
  await click(action("[data-rail]", {rail: other.root}));
  assert.equal(live.state().project.root, other.root);
  assert.equal(live.state().sid, "b");
  assert.equal(content.querySelector(".rt-code__projname").textContent, other.name);
  assert.match(sidebarList.html, /data-session="b"[^>]*aria-current="true"/);
  await click(create); // previously rendered button is from the other project
  assert.equal(calls.filter(([path]) => path === "/agent/session/new").length, 1);
  const retry = action("[data-sessionnew]", {sessionnew: other.root});
  fail = true;
  await click(retry);
  assert.equal(retry.disabled, false);
  assert.equal(live.state().sid, "b");
  assert.deepEqual(messages.at(-1), ["warn", "Could not start a new session", "Terminal unavailable"]);
}

function controllerPrefix() {
  return '\nconst E = String, ls = {get() {}, set() {}}, nodes = new Map(), box = {}, todosEl = {};' +
    '\nconst runDialog = {}, gitReviewDialog = {}, gitPushDialog = {}, gitWorkflowDialog = {};' +
    '\nconst poll = () => {}, pick = () => {}; let mode = "code", projectRequest = 0, rev, sessionInstance, failedRequest, used, contextBudget;\n';
}
verifyProjectRailClicks().then(() => console.log("Sidebar clicks create and select sessions, open recent projects, and preserve live titles."))
  .catch((error) => { console.error(error); process.exitCode = 1; });
