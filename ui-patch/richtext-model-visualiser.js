// Model Visualiser reads the traces started by this browser page.
"use strict";
(function (W) {
  if (!W.StrataSidebar || !W.StrataHostBase) return;
  const modeNow = () => W.StrataCode?.mode() === "code" ? "code" : "chat";
  const sessionNow = (mode) => mode === "code" ? W.StrataCode?.activeSession() :
    typeof chatId === "undefined" ? "" : String(chatId || "");
  const matches = (trace) => trace.mode === modeNow() && trace.session === sessionNow(trace.mode);
  const captureByMode = {chat: false, code: false};
  const traces = [];
  const eventNames = {
    started: "Code request accepted", request: "Model request sent", response: "Engine responded",
    first: "First text or tool event", tool_call: "Tool requested", tool_result: "Tool returned",
    output: "Model call ended", review_start: "Local completion check started", review_end: "Local completion check ended",
    frontier_start: "Frontier review or advice requested", frontier_end: "Frontier review or advice ended", finished: "Request ended",
  };
  const outcomes = {done: "Complete", plain: "Complete", checked: "Checked", error: "Error", stopped: "Stopped",
    needs_you: "Waiting for you", gave_up: "Stopped after retries", limit: "Reached limit"};
  const units = new Intl.NumberFormat();
  const time = (ms) => !Number.isFinite(ms) ? "Unavailable" : ms >= 1000 ? (ms / 1000).toFixed(2) + " s" : Math.round(ms) + " ms";
  const memory = (bytes) => Number.isFinite(bytes) ? (bytes / 1024 ** 3).toFixed(2) + " GiB" : "Unavailable";
  const text = (value) => typeof value === "string" ? value : JSON.stringify(value, null, 2);
  const parse = (value) => { try { return JSON.parse(value); } catch { return value; } };
  const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));
  const pre = (value) => "<pre>" + escape(text(value)) + "</pre>";
  const note = (value) => '<p class="rt-mv__meta">' + escape(value) + '</p>';
  const markdown = (value) => W.StrataRichText ? W.StrataRichText.markdown(value) : escape(value);
  const detailOf = (event) => event?.detail || {};
  let panel, select, capture, timer, pending, listKey, renderedTrace, renderedCall, renderedBody;

  const field = (name) => panel.querySelector("[data-mv-" + name + "]");
  const replace = (element, value) => { if (element.textContent !== value) element.textContent = value; };
  const disclosure = (title, badge, content, key, open = false) =>
    '<details class="rt-mv__card" data-mv-key="' + escape(key) + '"' + (open ? " open" : "") +
    '><summary><span>' + escape(title) + '</span><small>' + escape(badge) + '</small></summary>' +
    '<div class="rt-mv__card-body">' + content + '</div></details>';

  function unavailable(trace, item) {
    if (item?.payload_limited) return "Payload omitted because it exceeded the capture limit.";
    if (!trace.snapshot.raw) return "Payload capture was off for this request. Enable it before sending a new request.";
    return "This call has no captured payload yet.";
  }

  function latestUser(messages) {
    return Array.isArray(messages) ? messages.findLastIndex((message) => message?.role === "user") : -1;
  }

  function splitCodeContext(value) {
    // Older traces only have the wire text. Recognise the generated trailing blocks
    // by their complete format before changing how they are presented.
    let message = value;
    const blocks = [];
    const task = /(?:^|\r?\n\r?\n)\[Alter Code task state\]\r?\n(Historical excerpts and observed results from this session\.[^\r\n]*)\r?\n(\{[^\r\n]*\})\s*$/.exec(message);
    if (task) {
      const data = parse(task[2]);
      if (data && typeof data === "object") {
        blocks.unshift({title: "Saved task state", description: task[1], data});
        message = message.slice(0, task.index);
      }
    }
    const project = /(?:^|\r?\n\r?\n)\[Alter project state\]\r?\n(Today is \d{4}-\d{2}-\d{2}\. (?:Git: branch [^\r\n]+, \d+ changed file\(s\)\.|Not a git repository\.))\s*$/.exec(message);
    if (project) {
      blocks.unshift({title: "Project state", description: project[1]});
      message = message.slice(0, project.index);
    }
    return {message, blocks};
  }

  const roleLabels = {system: "System instructions", developer: "Developer instructions", user: "User message",
    assistant: "Assistant message", tool: "Tool message", function: "Function result"};

  const humanKeys = {first_session_request: "Original request", recent_prior_requests: "Recent requests",
    recorded_edit_paths: "Edited files", recorded_todos: "Tasks", recorded_test_results: "Test results",
    interrupted_actions: "Interrupted actions"};

  function jsonValue(value) {
    return value !== null && typeof value === "object";
  }

  function jsonTree(container, data, friendly = false) {
    const list = document.createElement("ul");
    list.className = "rt-mv__json-tree";
    for (const [key, value] of Object.entries(data)) {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.className = "rt-mv__json-key";
      label.textContent = Array.isArray(data) ? roleLabels[value?.role] || String(Number(key) + 1) :
        friendly ? humanKeys[key] || key.replaceAll("_", " ").replace(/^./, (ch) => ch.toUpperCase()) : key;
      if (jsonValue(value) || (typeof value === "string" && (value.length > 96 || /[\r\n]/.test(value)))) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        const badge = document.createElement("small");
        const count = jsonValue(value) ? Object.keys(value).length : 0;
        const noun = Array.isArray(value) ? "item" : "field";
        badge.textContent = jsonValue(value) ? count + " " + noun + (count === 1 ? "" : "s") : "Text";
        summary.append(label, badge);
        details.append(summary);
        details.addEventListener("toggle", () => {
          if (!details.open || summary.nextElementSibling) return;
          if (jsonValue(value)) jsonTree(details, value, friendly);
          else {
            const body = document.createElement("pre");
            body.className = "rt-mv__json-string";
            body.textContent = value;
            details.append(body);
          }
        });
        item.append(details);
      } else {
        const entry = document.createElement("span");
        entry.className = "rt-mv__json-value";
        entry.dataset.type = value === null ? "null" : typeof value;
        entry.textContent = typeof value === "string" ? value : String(value);
        const row = document.createElement("div");
        row.className = "rt-mv__json-row";
        row.append(label, entry);
        item.append(row);
      }
      list.append(item);
    }
    if (list.childElementCount) container.append(list);
    else container.insertAdjacentHTML("beforeend", note(Array.isArray(data) ? "Empty list." : "Empty object."));
  }

  function formattedJson(value) {
    const json = JSON.stringify(value, null, 2);
    const tokens = /"(?:[^"\\]|\\.)*"(?:[ \t]*:)?|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\b(?:true|false|null)\b/g;
    let html = "", offset = 0;
    for (const match of json.matchAll(tokens)) {
      const token = match[0], type = token.startsWith('"') ? (token.endsWith(":") ? "key" : "string") :
        /^(true|false)$/.test(token) ? "boolean" : token === "null" ? "null" : "number";
      html += escape(json.slice(offset, match.index)) + '<span data-type="' + type + '">' + escape(token) + '</span>';
      offset = match.index + token.length;
    }
    return '<pre class="rt-mv__json-source">' + html + escape(json.slice(offset)) + '</pre>';
  }

  function requestTitle(trace) {
    const payload = trace.calls.values().next().value?.request?.payload;
    if (payload === undefined) return "";
    const messages = parse(payload)?.messages;
    const at = latestUser(messages);
    const content = at < 0 ? "" : messages[at]?.content;
    const firstText = Array.isArray(content) ? content.find((part) => typeof part?.text === "string")?.text : content;
    const plain = trace.mode === "code" && typeof firstText === "string" ? splitCodeContext(firstText).message : firstText;
    const title = typeof plain === "string" ? plain.replace(/\s+/g, " ").trim() : "";
    return title.length > 90 ? title.slice(0, 89).trimEnd() + "…" : title;
  }

  function requestMessages(trace, call) {
    const item = call.request;
    if (item?.payload === undefined) return note(unavailable(trace, item));
    const body = parse(item.payload);
    if (!Array.isArray(body?.messages)) return note("This request has no message list. Open Raw JSON to inspect the captured body.");
    const messages = body.messages;
    const latest = latestUser(messages);
    const appended = [];
    const block = (message, i, highlight = false) => {
      const title = highlight ? "Latest user-role message" : roleLabels[message?.role] || "Message";
      const content = message?.content;
      const context = [];
      const renderText = (value) => {
        const parts = trace.mode === "code" && ["user", "tool"].includes(message.role) ?
          splitCodeContext(value) : {message: value, blocks: []};
        context.push(...parts.blocks);
        if (!parts.message) return "";
        if (["tool", "function"].includes(message.role)) return pre(parts.message);
        return '<div class="st-bubble rt-mv__markdown">' + markdown(parts.message) + '</div>';
      };
      let formatted = "";
      if (typeof content === "string") formatted = renderText(content);
      else if (Array.isArray(content)) {
        for (const part of content) {
          if (typeof part?.text === "string") formatted += renderText(part.text);
          else formatted += note(part?.type === "image_url" ? "Image attachment" : "Attachment · " + (part?.type || "unknown type"));
        }
      } else if (content != null) formatted = pre(content);
      const panels = context.map((part, j) => disclosure(part.title, "",
        part.data ? '<div data-mv-task-json="' + escape(JSON.stringify(part.data)) + '"></div>' + note(part.description) :
          note(part.description), "context-" + i + "-" + j)).join("");
      if (highlight) appended.push(panels);
      else if (panels) formatted += panels;
      if (Array.isArray(message?.tool_calls)) {
        formatted += message.tool_calls.map((tool, j) => disclosure(tool?.function?.name || "Tool call", "Arguments",
          formatArguments(parse(tool?.function?.arguments)), "history-tool-" + i + "-" + j)).join("");
      }
      return disclosure(title, String(i + 1) + " / " + messages.length, formatted || note("No text."), "message-" + i, highlight);
    };
    const instructions = [], history = [];
    messages.forEach((message, i) => {
      if (["system", "developer"].includes(message?.role)) instructions.push(block(message, i));
      else if (i !== latest) history.push(block(message, i));
    });
    const schemas = Array.isArray(body.tools) ? body.tools : [];
    return (latest >= 0 ? '<div class="rt-mv__highlight">' + block(messages[latest], latest, true) + '</div>' + appended.join("") : "") +
      instructions.join("") + (history.length ? disclosure("Conversation and tool history",
        history.length + (history.length === 1 ? " message" : " messages"), history.join(""), "history") : "") +
      (schemas.length ? disclosure("Available tools", String(schemas.length),
        '<ul class="rt-mv__schema">' + schemas.map((tool) => '<li><code>' + escape(tool?.function?.name || tool?.name || tool?.type || "Tool") + '</code></li>').join("") +
        '</ul>' + note("Open Raw JSON to inspect the full tool schemas."), "schemas") : "") +
      (!messages.length ? note("No messages were sent.") : "");
  }

  function formatArguments(args) {
    if (args === undefined || args === null) return note("No arguments were reported.");
    if (typeof args !== "object" || Array.isArray(args)) return pre(args);
    const rows = Object.entries(args);
    return rows.length ? '<table class="rt-mv__args"><thead><tr><th scope="col">Argument</th><th scope="col">Value</th></tr></thead><tbody>' +
      rows.map(([key, value]) => '<tr><th scope="row"><code>' + escape(key) + '</code></th><td>' + pre(value) + '</td></tr>').join("") +
      '</tbody></table>' : note("This tool has no arguments.");
  }

  function toolEvents(trace, call) {
    const tools = call.events.filter((event) => ["tool_call", "tool_result"].includes(event.kind));
    if (!tools.length) return note(call.output ? "No tool exchanges were reported for this call." : "Waiting for tool exchanges.");
    return tools.map((event, i) => {
      const d = detailOf(event), input = event.kind === "tool_call";
      let content = note(unavailable(trace, event));
      if (event.payload !== undefined) {
        const body = parse(event.payload);
        if (input) content = formatArguments(body?.arguments ?? body?.invalid_arguments);
        else {
          const hasModelOutput = body?.to_model !== undefined;
          const output = body?.to_model ?? body?.text ?? body?.result ?? body?.content;
          content = output === undefined ? note("This tool did not report output text.") :
            '<h4>' + (hasModelOutput ? "Prepared for the model" : "Reported output") + '</h4>' + pre(output);
          if (body?.tool_output !== undefined && body.tool_output !== output) {
            content += disclosure("Original tool output", "", pre(body.tool_output), "original-" + i);
          }
        }
      }
      const duration = d.ms ?? d.observed_ms ?? d.elapsed_ms;
      const badge = input ? "Arguments" : [d.skipped ? "Skipped" : d.ok === false ? "Failed" : d.ok === true ? "Succeeded" : "",
        Number.isFinite(duration) ? time(duration) : ""].filter(Boolean).join(" · ");
      return disclosure((input ? "Tool call · " : "Tool result · ") + (d.name || "Tool"), badge, content,
        "tool-" + i);
    }).join("");
  }

  function visibleResponse(trace, call) {
    const item = call.output;
    if (item?.payload === undefined) {
      return note(item ? (item.payload_limited || !trace.snapshot.raw ? unavailable(trace, item) :
        "No visible response text was captured for this call.") : "Waiting for the model to finish this call.");
    }
    const content = parse(item.payload)?.content;
    return typeof content === "string" && content ? '<div class="rt-mv__card rt-mv__reply st-bubble rt-mv__markdown">' +
      markdown(content) + '</div>' : note("No visible response text was captured for this call.");
  }

  function rawPayloads(trace, call) {
    if (!trace.snapshot.raw) return note(unavailable(trace));
    const labels = {request: "Request body", output: "Visible response", tool_call: "Tool call", tool_result: "Tool result"};
    const items = call.events.map((item, i) => {
      if (item.payload === undefined && !item.payload_limited) return "";
      const body = item.payload_limited ? note(unavailable(trace, item)) :
        '<div data-mv-raw-tree="' + i + '"></div>' + disclosure("JSON source", "", '<div data-mv-raw-source="' +
        i + '"></div>', "raw-source-" + i);
      return disclosure(labels[item.kind] || "Payload", detailOf(item).name || "", body, "raw-" + i, item.kind === "request");
    }).join("");
    return items || note("Waiting for captured payloads.");
  }

  function mountJsonViews(content, call) {
    for (const tree of content.querySelectorAll("[data-mv-task-json]")) {
      jsonTree(tree, JSON.parse(tree.dataset.mvTaskJson), true);
      delete tree.dataset.mvTaskJson;
    }
    for (const tree of content.querySelectorAll("[data-mv-raw-tree]")) {
      const value = parse(call.events[Number(tree.dataset.mvRawTree)].payload);
      if (jsonValue(value)) jsonTree(tree, value);
      else tree.innerHTML = pre(value);
    }
    for (const source of content.querySelectorAll("[data-mv-raw-source]")) {
      const parent = source.closest("details");
      const show = () => {
        if (!parent.open || source.firstChild) return;
        const value = parse(call.events[Number(source.dataset.mvRawSource)].payload);
        source.innerHTML = formattedJson(value);
      };
      parent.addEventListener("toggle", show);
      show();
    }
  }

  function eventRows(events) {
    return '<ol class="rt-mv__events">' + events.map((event) => {
      const d = detailOf(event);
      const duration = d.ms ?? d.observed_ms ?? d.elapsed_ms;
      const summary = [d.name, d.status ? "HTTP " + d.status : "", d.outcome ? outcomes[d.outcome] || d.outcome : "",
        d.skipped ? "Skipped" : d.stopped ? "Stopped" : d.ok === false || d.failed ? "Failed" : "",
        Number.isFinite(duration) ? time(duration) : ""].filter(Boolean).join(" · ");
      return '<li><time>+' + time(event.at) + '</time><div><strong>' + escape(eventNames[event.kind] || event.kind) +
        '</strong>' + (summary ? '<small>' + escape(summary) + '</small>' : "") + '</div></li>';
    }).join("") + '</ol>';
  }

  function reuseSummary(call) {
    const d = detailOf(call.output), queued = detailOf(call.request).queue_ms;
    const total = d.prompt_tokens, reused = d.cached_tokens;
    const known = Number.isInteger(total) && Number.isInteger(reused) && reused >= 0 && total >= reused;
    const fresh = known ? total - reused : null;
    const timing = [];
    if (queued > 0) timing.push(["Wait before send", time(queued)]);
    if (call.first) timing.push(["First output", time(detailOf(call.first).elapsed_ms)]);
    if (call.output) {
      timing.push(["Prompt reading", time(d.prompt_ms)], ["Generation", time(d.predicted_ms ?? d.decode_ms)]);
      if (Number.isInteger(d.completion_tokens)) timing.push(["Output tokens", units.format(d.completion_tokens)]);
    }
    return '<section class="rt-mv__reuse"><div class="rt-mv__row"><h3>Prompt reuse</h3><small>' +
      (Number.isInteger(total) ? units.format(total) + " input tokens" : "") + '</small></div>' +
      (known ? (total ? '<div class="rt-mv__bar" aria-hidden="true"><span style="width:' + (100 * reused / total) + '%"></span></div>' : "") +
        '<div class="rt-mv__legend"><span><i></i><strong>' + units.format(reused) + '</strong> reused</span>' +
        '<span><i></i><strong>' + units.format(fresh) + '</strong> read fresh</span></div>' :
        note(call.output ? "The engine did not report a prompt reuse split." : "Waiting for token usage.")) +
      (timing.length ? '<dl class="rt-mv__timing">' + timing.map(([label, value]) =>
        '<div><dt>' + label + '</dt><dd>' + value + '</dd></div>').join("") + '</dl>' : "") + '</section>';
  }

  function renderMemory(trace) {
    const sample = trace.memory || {}, kv = trace.kvCache || {};
    replace(field("ram"), memory(sample.ram_used));
    replace(field("vram"), memory(sample.gpu_mem_used));
    replace(field("memory-state"), trace.memory ? "Latest system sample" : "No system sample");

    const active = field("kv-active");
    const hasPlacement = ["streaming", "lazy_streaming", "elastic"].includes(kv.mode);
    active.hidden = !hasPlacement;
    if (hasPlacement) {
      const gib = (value) => value.toFixed(2) + " GiB";
      const cells = Number.isInteger(kv.gpu_cells) ? units.format(kv.gpu_cells) +
        (Number.isInteger(kv.context_cells) ? " of " + units.format(kv.context_cells) : "") +
        (kv.mode === "elastic" ? " cache cells" : " cells per attention layer") : "";
      replace(field("kv-mode"), (kv.mode === "elastic" ? "Elastic GPU cache" : "KV streaming") + " · Strata engine log");
      replace(field("kv-gpu"), [Number.isFinite(kv.gpu_gib) ? gib(kv.gpu_gib) : "", cells].filter(Boolean).join(" · ") || "Unavailable");
      replace(field("kv-ram"), Number.isFinite(kv.ram_gib) ? gib(kv.ram_gib) + " pinned" :
        Number.isFinite(kv.ram_start_gib) ? gib(kv.ram_start_gib) + " pinned at startup" +
          (Number.isFinite(kv.ram_reserved_gib) ? " · " + gib(kv.ram_reserved_gib) + " reserved" : "") :
          "Unavailable");
      replace(field("kv-scope"), kv.mode === "elastic" ?
        "Latest reported GPU allocation or cell count. Active KV in RAM is not quantified here." :
        "The GPU cell count is a resident window. Strata did not report a GPU byte count for this window.");
    }
    field("kv-unavailable").hidden = hasPlacement;
    const parked = field("kv-parked");
    parked.hidden = !Number.isFinite(kv.parked_ram_bytes);
    if (!parked.hidden) replace(parked, "Parked conversations in RAM · " + memory(kv.parked_ram_bytes) +
      (Number.isInteger(kv.parked_count) ? " · " + units.format(kv.parked_count) + (kv.parked_count === 1 ? " conversation" : " conversations") : "") +
      " · Strata /metrics");
  }

  function refreshList() {
    const mode = modeNow(), label = mode === "code" ? "Code request" : "Chat request";
    replace(field("select-label"), label);
    capture.checked = captureByMode[mode];
    const available = traces.filter(matches);
    const key = [mode, sessionNow(mode), ...available.map((trace) => trace.id)].join(",");
    if (key === listKey) return;
    listKey = key;
    const previous = select.value;
    select.replaceChildren(...available.map((trace) => new Option(label + " · " +
      new Date(trace.at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"}), trace.id)));
    if (!available.length) select.add(new Option("No requests captured", ""));
    if (available.some((trace) => trace.id === previous)) select.value = previous;
  }

  function addEvents(trace, events) {
    for (const event of events) {
      trace.events.push(event);
      if (!event.call) { trace.requestEvents.push(event); continue; }
      let call = trace.calls.get(event.call);
      if (!call) {
        call = {number: event.call, events: []};
        trace.calls.set(event.call, call);
        if (trace.follow) trace.selected = call.number;
      }
      call.events.push(event);
      if (["request", "first", "output"].includes(event.kind)) call[event.kind] = event;
    }
  }

  function callName(trace, call) {
    return detailOf(call.request).name || (trace.mode === "chat" ? "Chat reply" : "Code");
  }

  const views = {messages: "Messages", tools: "Tools", response: "Response", raw: "Raw JSON", timing: "Timing"};

  function render(trace) {
    const switched = renderedTrace !== trace;
    if (switched) {
      renderedTrace = trace;
      renderedCall = null;
      renderedBody = null;
      field("calls").replaceChildren();
      field("memory").open = false;
      field("request-events").open = false;
    }
    const data = trace?.snapshot;
    const ended = data?.done || trace?.requestEvents.some((event) => event.kind === "finished");
    const finish = trace?.requestEvents.findLast((event) => event.kind === "finished");
    const status = trace?.error || (data ? (ended ? outcomes[detailOf(finish).outcome] || "Ended" : "Live") :
      trace ? "Loading trace…" : modeNow() === "code" ? "Send a message in this Code session to start a trace." : "Send a message in Chat to start a trace.");
    replace(field("status"), status);
    field("status").dataset.state = trace?.error || status === "Error" ? "error" : status === "Complete" ? "complete" : status === "Live" ? "live" : "";
    field("frame").hidden = !data;
    if (!data) return;
    const engine = data.engine === "polystrata" ? "PolyStrata" : data.engine === "strata" ? "Strata" : "Waiting for engine";
    if (trace.title === undefined && trace.calls.size) trace.title = requestTitle(trace);
    const title = field("request-title");
    replace(title, trace.title || "");
    title.hidden = !trace.title;
    replace(field("engine"), [engine, data.raw ? "Payload captured" : "Timing and events only",
      data.dropped ? units.format(data.dropped) + " events omitted" : ""].filter(Boolean).join(" · "));
    renderMemory(trace);
    field("request-events").hidden = !trace.requestEvents.length;
    if (switched || trace.drawnRequestEvents !== trace.requestEvents.length) {
      field("request-events-body").innerHTML = eventRows(trace.requestEvents);
      trace.drawnRequestEvents = trace.requestEvents.length;
    }
    const rail = field("calls");
    for (const call of trace.calls.values()) {
      let button = rail.querySelector('[data-mv-call="' + call.number + '"]');
      if (!button) {
        button = document.createElement("button");
        button.type = "button";
        button.dataset.mvCall = call.number;
        button.innerHTML = "<strong></strong><small></small>";
        rail.append(button);
      }
      replace(button.firstChild, "Call " + call.number + " · " + callName(trace, call));
      replace(button.lastChild, call.output ? time(detailOf(call.output).elapsed_ms) : "In progress");
      button.setAttribute("aria-current", call.number === trace.selected ? "true" : "false");
    }
    const call = trace.calls.get(trace.selected);
    field("work").hidden = !call;
    field("waiting").hidden = !!call;
    if (!call) {
      replace(field("waiting"), ended ? "No model calls were recorded." : "Waiting for the first model call.");
      return;
    }
    replace(field("title"), "Call " + call.number + " · " + callName(trace, call));
    replace(field("duration"), call.output ? time(detailOf(call.output).elapsed_ms) : "In progress");
    const metrics = reuseSummary(call);
    if (call !== renderedCall || metrics !== call.metrics) field("metrics").innerHTML = metrics;
    call.metrics = metrics;
    renderedCall = call;
    for (const button of field("tabs").children) button.setAttribute("aria-pressed", String(button.dataset.mvView === trace.view));
    const revision = trace.view === "messages" ? call.request : trace.view === "response" ? call.output : call.events.length;
    if (renderedBody?.call === call && renderedBody.view === trace.view && renderedBody.revision === revision) return;
    const content = field("content");
    const sameView = renderedBody?.call === call && renderedBody.view === trace.view;
    const old = sameView ? new Map([...content.querySelectorAll("details[data-mv-key]")].map((item) =>
      [item.dataset.mvKey, item.open])) : new Map();
    content.innerHTML = ({
      messages: () => requestMessages(trace, call),
      tools: () => toolEvents(trace, call),
      response: () => visibleResponse(trace, call),
      raw: () => rawPayloads(trace, call),
      timing: () => eventRows(call.events),
    })[trace.view]();
    for (const item of content.querySelectorAll("details[data-mv-key]")) {
      if (old.has(item.dataset.mvKey)) item.open = old.get(item.dataset.mvKey);
    }
    mountJsonViews(content, call);
    renderedBody = {call, view: trace.view, revision};
  }

  async function poll() {
    refreshList();
    const trace = traces.find((item) => item.id === select.value);
    render(trace);
    if (!trace || trace.loading || trace.expired || trace.snapshot?.done || pending) return;
    pending = trace.loading = true;
    try {
      const code = trace.mode === "code", after = trace.events.length;
      const response = await fetch(W.StrataHostBase + (code ? "/agent/trace" : "/replies/trace"), {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({id: trace.id, trace_key: trace.key, ...(code ? {after} : {})}),
      });
      if (response.status === 404) trace.expired = true;
      if (!response.ok) throw new Error(trace.expired ? "This trace expired or the host restarted." : "Could not read the trace.");
      const data = await response.json();
      addEvents(trace, code ? data.events : data.events.slice(after));
      if (Object.keys(data.memory).length) trace.memory = data.memory;
      const {parked_ram_bytes, parked_count, ...placement} = data.kv_cache || {};
      trace.kvCache = {
        ...(placement.mode ? placement : trace.kvCache),
        parked_ram_bytes: parked_ram_bytes ?? trace.kvCache?.parked_ram_bytes,
        parked_count: parked_count ?? trace.kvCache?.parked_count,
      };
      trace.snapshot = data;
      trace.error = "";
    } catch (error) {
      trace.error = error.message || "Could not read the trace.";
    } finally {
      pending = trace.loading = false;
      if (trace.id === select.value && matches(trace) && W.StrataSidebar.isOpen("modelvisualiser")) render(trace);
    }
  }

  W.StrataSidebar.register({id: "modelvisualiser", icon: "↝", title: "Model Visualiser",
    mount(el) {
      el.innerHTML = `<div class="rt-mv">
        <div class="rt-mv__request">
          <label class="rt-mv__select"><span data-mv-select-label>Chat request</span><select class="rt-f__sel"></select></label>
          <label class="rt-mv__capture"><input type="checkbox"> Capture payloads for new requests</label>
          <p class="rt-mv__meta">Capture can include chat history, files and tool data. It stays on the Alter host and this page temporarily.</p>
          <p class="rt-mv__status" data-mv-status role="status"></p>
        </div>
        <div data-mv-frame hidden>
          <div class="rt-mv__engine"><strong data-mv-request-title hidden></strong><p data-mv-engine></p></div>
          <div class="rt-mv__layout">
            <nav class="rt-mv__rail" aria-label="Model calls">
              <h3>Model calls</h3><div data-mv-calls></div>
            </nav>
            <div class="rt-mv__work">
              <p class="rt-mv__meta" data-mv-waiting></p>
              <section data-mv-work hidden>
                <div class="rt-mv__row"><h3 data-mv-title></h3><span class="rt-mv__elapsed" data-mv-duration></span></div>
                <div data-mv-metrics></div>
                <div class="rt-mv__tabs" data-mv-tabs aria-label="Call views">
                  ${Object.entries(views).map(([key, label]) => '<button type="button" aria-pressed="false" data-mv-view="' + key + '">' + label + '</button>').join("")}
                </div>
                <div class="rt-mv__view" data-mv-content></div>
              </section>
              <details class="rt-mv__memory" data-mv-memory>
                <summary>Memory <small data-mv-memory-state></small></summary>
                <dl class="rt-mv__timing"><div><dt>System RAM</dt><dd data-mv-ram></dd></div><div><dt>GPU VRAM</dt><dd data-mv-vram></dd></div></dl>
                <section class="rt-mv__kv" aria-label="KV cache placement">
                  <h4>Active KV cache</h4>
                  <div data-mv-kv-active hidden>
                    <p class="rt-mv__meta" data-mv-kv-mode></p>
                    <dl class="rt-mv__timing">
                      <div><dt>GPU VRAM</dt><dd data-mv-kv-gpu></dd></div>
                      <div><dt>System RAM</dt><dd data-mv-kv-ram></dd></div>
                    </dl>
                    <p class="rt-mv__meta" data-mv-kv-scope></p>
                  </div>
                  <p class="rt-mv__meta" data-mv-kv-unavailable>KV placement was unavailable for this engine trace.</p>
                  <p class="rt-mv__meta" data-mv-kv-parked hidden></p>
                </section>
              </details>
              <details class="rt-mv__memory" data-mv-request-events hidden>
                <summary>Request events</summary><div data-mv-request-events-body></div>
              </details>
            </div>
          </div>
        </div>
      </div>`;
      panel = el;
      select = el.querySelector("select");
      capture = el.querySelector("input");
      capture.addEventListener("change", () => { captureByMode[modeNow()] = capture.checked; });
      select.addEventListener("change", poll);
      el.addEventListener("click", (event) => {
        const control = event.target.closest("button[data-mv-call], button[data-mv-view]");
        const trace = traces.find((item) => item.id === select.value && matches(item));
        if (!control || !trace) return;
        if (control.dataset.mvCall) {
          trace.selected = Number(control.dataset.mvCall);
          trace.follow = trace.selected === [...trace.calls.keys()].at(-1);
        } else trace.view = control.dataset.mvView;
        render(trace);
      });
    },
    show() { poll(); clearInterval(timer); timer = setInterval(poll, 1200); },
    hide() { clearInterval(timer); },
  });

  W.addEventListener("strata:mode", () => { if (W.StrataSidebar.isOpen("modelvisualiser")) poll(); });

  W.AlterModelVisualiser = {
    capture: (mode = "chat") => captureByMode[mode],
    track(id, key, session, mode = "chat") {
      if (typeof id !== "string" || typeof key !== "string") return;
      const trace = {id, key, session, mode, at: Date.now(), events: [], requestEvents: [], calls: new Map(),
        follow: true, view: "messages"};
      traces.unshift(trace);
      traces.length = Math.min(traces.length, 12);
      refreshList();
      if (matches(trace)) select.value = id;
      if (W.StrataSidebar.isOpen("modelvisualiser")) poll();
    },
  };
})(window);
