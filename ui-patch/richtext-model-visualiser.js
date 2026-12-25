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
  const names = {
    started: "Code request accepted",
    request: "Alter sent the model request",
    response: "Engine responded",
    first: "First text or tool event",
    tool_call: "Tool requested",
    tool_result: "Tool returned",
    output: "Model call ended",
    review_start: "Local completion check started",
    review_end: "Local completion check ended",
    frontier_start: "Frontier review or advice requested",
    frontier_end: "Frontier review or advice ended",
    finished: "Request ended",
  };
  const counts = new Intl.NumberFormat();
  const time = (ms) => ms >= 1000 ? (ms / 1000).toFixed(2) + " s" : Math.round(ms) + " ms";
  const memory = (bytes) => typeof bytes === "number" ? (bytes / 1024 ** 3).toFixed(2) + " GiB" : "Unavailable";
  let select, selectLabel, capture, trackStatus, readings, timeline, timer, pending, shown, listKey, drawn = 0;

  function reset() {
    shown = select.value;
    drawn = 0;
    timeline.replaceChildren();
    readings.textContent = "";
    trackStatus.textContent = shown ? "Loading trace…" : modeNow() === "code" ?
      "Send a message in this Code session to see its timeline." : "Send a message in Chat to see its timeline.";
  }

  function refreshList() {
    const mode = modeNow();
    const label = mode === "code" ? "Code request" : "Chat request";
    selectLabel.textContent = label;
    capture.checked = captureByMode[mode];
    const available = traces.filter(matches);
    const nextKey = [mode, sessionNow(mode), ...available.map((trace) => trace.id)].join(",");
    if (nextKey === listKey) return;
    listKey = nextKey;
    const previous = select.value;
    select.replaceChildren();
    for (const trace of available) {
      const stamp = new Date(trace.at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"});
      select.add(new Option(label + " · " + stamp, trace.id));
    }
    if (!select.options.length) select.add(new Option("No requests captured", ""));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
    if (shown !== select.value || !shown) reset();
  }

  function step(event) {
    const li = document.createElement("li");
    const label = document.createElement("strong"), stamp = document.createElement("time");
    label.textContent = names[event.kind] || event.kind;
    stamp.textContent = "+" + time(event.at);
    li.append(stamp, label);
    const d = event.detail, info = [];
    if (event.call) info.push("Call " + event.call);
    if (d.name) info.push(d.name);
    if (d.tool_id) info.push("Tool " + d.tool_id.slice(-8));
    if (d.queue_ms > 0) info.push("Wait before send " + time(d.queue_ms));
    if (d.skipped) info.push("Skipped");
    else if (d.stopped) info.push("Stopped");
    else if (d.ok === false || d.failed) info.push("Failed");
    if (d.status) info.push("HTTP " + d.status);
    if (Number.isInteger(d.messages)) info.push(counts.format(d.messages) + " messages");
    if (Number.isInteger(d.unchanged)) {
      info.push(d.unchanged + " unchanged at start", d.changed + " new or changed after");
      if (d.removed) info.push(d.removed + " previous messages after that point");
    }
    if (d.outcome) info.push({done: "Complete", plain: "Complete", checked: "Checked", error: "Error", stopped: "Stopped",
      needs_you: "Waiting for you", gave_up: "Stopped after retries", limit: "Reached limit"}[d.outcome] || d.outcome);
    const duration = d.ms ?? d.observed_ms ?? d.elapsed_ms;
    if (duration !== undefined) info.push(time(duration));
    if (event.kind === "output") {
      if (d.prompt_tokens !== undefined) info.push(counts.format(d.prompt_tokens) + " reported input tokens");
      if (d.cached_tokens !== undefined && d.cached_tokens <= d.prompt_tokens) {
        info.push(counts.format(d.cached_tokens) + " reused", counts.format(d.prompt_tokens - d.cached_tokens) + " fresh");
      } else info.push("Reuse unavailable");
      if (d.completion_tokens !== undefined) info.push(counts.format(d.completion_tokens) + " generated");
      info.push(d.prompt_ms === undefined ? "Prefill unavailable" : "Prefill " + time(d.prompt_ms));
      const decode = d.predicted_ms ?? d.decode_ms;
      info.push(decode === undefined ? "Decode unavailable" : "Decode " + time(decode));
    }
    if (info.length) {
      const meta = document.createElement("div");
      meta.className = "rt-mv__meta";
      meta.textContent = info.join(" · ");
      li.append(meta);
    }
    if (event.payload !== undefined) {
      const details = document.createElement("details"), summary = document.createElement("summary");
      summary.textContent = {request: "Request body", output: "Visible output", tool_call: "Tool call", tool_result: "Tool result"}[event.kind];
      details.append(summary);
      details.addEventListener("toggle", () => {
        if (!details.open || details.lastChild !== summary) return;
        const pre = document.createElement("pre");
        try { pre.textContent = JSON.stringify(JSON.parse(event.payload), null, 2); }
        catch { pre.textContent = event.payload; }
        details.append(pre);
      });
      li.append(details);
    } else if (event.payload_limited) {
      const meta = document.createElement("div");
      meta.className = "rt-mv__meta";
      meta.textContent = "Payload omitted. Capture limit reached.";
      li.append(meta);
    }
    return li;
  }

  async function poll() {
    refreshList();
    const trace = traces.find((t) => t.id === shown);
    if (!trace || pending) return;
    if (trace.expired) { trackStatus.textContent = "This trace expired or the host restarted."; return; }
    pending = true;
    try {
      if (!trace.snapshot?.done) {
        const code = trace.mode === "code";
        const after = trace.snapshot?.events.length || 0;
        const response = await fetch(W.StrataHostBase + (code ? "/agent/trace" : "/replies/trace"), {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({id: trace.id, trace_key: trace.key, ...(code ? {after} : {})}),
        });
        if (response.status === 404) trace.expired = true;
        if (!response.ok) throw new Error(trace.expired ? "This trace expired or the host restarted." : "Could not read the trace.");
        const data = await response.json();
        if (code && after) data.events = trace.snapshot.events.concat(data.events);
        trace.snapshot = data;
      }
      if (trace.id !== shown || !matches(trace) || !W.StrataSidebar.isOpen("modelvisualiser")) return;
      const data = trace.snapshot;
      if (Object.keys(data.memory).length) trace.memory = data.memory;
      const sample = trace.memory || {};
      readings.textContent = [
        data.engine === "polystrata" ? "PolyStrata" : data.engine === "strata" ? "Strata" : "Waiting for engine",
        "Sampled RAM " + memory(sample.ram_used),
        "Sampled VRAM " + memory(sample.gpu_mem_used),
      ].join(" · ");
      const complete = data.done || data.events.some((event) => event.kind === "finished");
      trackStatus.textContent = [complete ? "Request ended" : "Live", data.raw ? "Payload capture on" : "Timing and events only",
        data.dropped ? data.dropped + " additional steps omitted" : ""].filter(Boolean).join(" · ");
      for (const event of data.events.slice(drawn)) timeline.append(step(event));
      drawn = data.events.length;
    } catch (error) {
      if (trace.id === shown) trackStatus.textContent = error.message || "Could not read the trace.";
    } finally {
      pending = false;
    }
  }

  W.StrataSidebar.register({id: "modelvisualiser", icon: "↝", title: "Model Visualiser",
    mount(el) {
      el.innerHTML = `<div class="rt-mv">
        <label class="rt-mv__select"><span data-mv-select-label>Chat request</span><select class="rt-f__sel"></select></label>
        <label class="rt-mv__capture"><input type="checkbox"> Capture payloads for new requests</label>
        <p class="rt-mv__meta">Payloads can include chat history, files and tool data. Capture is temporary and stays on the Alter host and this page.</p>
        <p class="rt-mv__meta" data-mv-status role="status"></p>
        <p class="rt-mv__meta" data-mv-memory></p>
        <ol class="rt-mv__steps" aria-label="Request timeline"></ol>
      </div>`;
      select = el.querySelector("select");
      selectLabel = el.querySelector("[data-mv-select-label]");
      capture = el.querySelector("input");
      capture.addEventListener("change", () => { captureByMode[modeNow()] = capture.checked; });
      trackStatus = el.querySelector("[data-mv-status]");
      readings = el.querySelector("[data-mv-memory]");
      timeline = el.querySelector("ol");
      select.addEventListener("change", () => { reset(); poll(); });
    },
    show() { poll(); clearInterval(timer); timer = setInterval(poll, 1200); },
    hide() { clearInterval(timer); },
  });

  W.addEventListener("strata:mode", () => { if (W.StrataSidebar.isOpen("modelvisualiser")) poll(); });

  W.AlterModelVisualiser = {
    capture: (mode = "chat") => captureByMode[mode],
    track(id, key, session, mode = "chat") {
      if (typeof id !== "string" || typeof key !== "string") return;
      const trace = {id, key, session, mode, at: Date.now()};
      traces.unshift(trace);
      traces.length = Math.min(traces.length, 12);
      refreshList();
      if (matches(trace)) { select.value = id; reset(); }
      if (W.StrataSidebar.isOpen("modelvisualiser")) poll();
    },
  };
})(window);
