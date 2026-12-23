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
  const history = new Element(), projectHistory = new Element(), tabs = new Element();
  const nativeChat = new Element("button"), nativeCode = new Element("button"), nativeNew = new Element("button");
  const baseChat = new Element("button"), nativeMode = new Element();
  baseChat.setAttribute("aria-selected", "false");
  tabs.querySelector = () => baseChat;
  header.querySelector = () => tabs;
  header.append(tabs);
  sidebar.append(history, projectHistory);
  main.append(sidebar);
  const id = {"sidebar": sidebar, "sidebar-new": nativeNew};
  const selectors = {"main": main, "header.st-header": header, ".rt-mode": nativeMode,
    '.rt-mode [data-mode="chat"]': nativeChat, '.rt-mode [data-mode="code"]': nativeCode};
  document.getElementById = (key) => id[key] || null;
  document.querySelector = (key) => selectors[key] || null;
  const window = new Element();
  let mode = initialMode, project = {name: "Replenishment policy", root: "F:\\projects\\policy", git: {branch: "main"}};
  let pickCount = 0, narrow = false;
  window.StrataCode = {mode: () => mode, project: () => project, pickProject() { pickCount++; }};
  window.matchMedia = () => ({matches: narrow});
  nativeChat.addEventListener("click", () => { mode = "chat"; window.emit("strata:mode"); });
  nativeCode.addEventListener("click", () => { mode = "code"; window.emit("strata:mode"); });
  const storage = new Map([["strata.sidebar.open.code", '"files"']]);
  const localStorage = {getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value)};
  const timers = [];
  vm.runInNewContext(start + restore + "\n})(window);", {window, document, localStorage, setTimeout: (cb) => timers.push(cb)});
  return {document, sidebar, main, header, history, projectHistory, nativeNew, baseChat, timers, window,
    setProject(value) { project = value; window.emit("strata:project-info"); },
    setPhone(value) { narrow = value; }, picked: () => pickCount};
}

const f = fixture();
const dock = f.window.StrataSidebar;
const preview = dock.register({id: "preview", title: "Preview", icon: "▣"});
const changes = dock.register({id: "changes", title: "Changes", icon: "⎇"});
const files = dock.register({id: "files", title: "Files", icon: "▦"});
const extras = dock.register({id: "computer", title: "Computer", icon: "⌨"});
const strip = files.button.parent.parent.parent;
const projectGroup = strip.children[0], allTools = strip.children.at(-1);
const context = f.sidebar.children[0];
const modeSwitch = f.header.children[0];
const pane = f.main.children[1];

assert(f.sidebar.classList.contains("rt-dock"));
assert.equal(strip.parent, f.sidebar);
assert.equal(f.sidebar.children.at(-1), strip);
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
assert.equal(f.sidebar.children[1], strip);
assert.equal(projectGroup.open, true);
assert.equal(context.querySelector(".rt-dock__new").hidden, true);
assert.equal(context.querySelector(".rt-dock__project").querySelector("strong").textContent, "Replenishment policy");
context.querySelector(".rt-dock__project").click();
assert.equal(f.picked(), 1);
assert(dock.isOpen("files"));
assert.equal(files.button.getAttribute("aria-pressed"), "true");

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

strip.emit("click", {target: changes.button});
assert(dock.isOpen("changes"));
modeSwitch.emit("click", {target: modeSwitch.children[0]});
assert(!dock.isOpen("changes"));
assert.equal(f.sidebar.children.at(-1), strip);
f.setPhone(true);
modeSwitch.emit("click", {target: modeSwitch.children[1]});
assert(!dock.isOpen("changes"));
strip.emit("click", {target: changes.button});
assert(dock.isOpen("changes")); // the existing phone sheet clicks the same registered button

const late = fixture("code");
late.window.StrataSidebar.register({id: "files", title: "Files", icon: "▦"});
assert(!late.window.StrataSidebar.isOpen("files"));
late.timers.splice(0).forEach((callback) => callback());
assert(late.window.StrataSidebar.isOpen("files"));
console.log("Docked navigation checks passed for Chat, Code, project context, panel badges, focus, and the phone menu.");
