// Model Visualiser reads browser-owned Chat traces from the Alter host.
"use strict";
(function (W) {
  if (!W.StrataSidebar || !W.StrataHostBase) return;
  const chatNow = () => typeof chatId === "undefined" ? "" : String(chatId || "");
  const traces = [];
  const names = {
    request: "Alter sent the model request",
    response: "Engine responded",
    first: "First text or tool event",
    tool_call: "Tool requested",
    tool_result: "Tool returned",
    output: "Model call ended",
    review_start: "Local completion check started",
    review_end: "Local completion check ended",
    finished: "Chat request ended",
  };
  const counts = new Intl.NumberFormat();
  const time = (ms) => ms >= 1000 ? (ms / 1000).toFixed(2) + " s" : Math.round(ms) + " ms";
  const memory = (bytes) => typeof bytes === "number" ? (bytes / 1024 ** 3).toFixed(2) + " GiB" : "Unavailable";
  let select, capture, trackStatus, readings, timeline, timer, pending, shown, listKey, drawn = 0;

  function reset() {
    shown = select.value;
    drawn = 0;
    timeline.replaceChildren();
    readings.textContent = "";
    trackStatus.textContent = shown ? "Loading trace…" : "Send a message in Chat to see its timeline.";
  }

  function refreshList() {
    const available = traces.filter((trace) => trace.chat === chatNow());
    const nextKey = available.map((trace) => trace.id).join(",");
    if (nextKey === listKey) return;
    listKey = nextKey;
    const previous = select.value;
    select.replaceChildren();
    for (const trace of available) {
      const label = new Date(trace.at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"});
      select.add(new Option("Chat request · " + label, trace.id));
    }
    if (!select.options.length) select.add(new Option("No requests captured", ""));
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
    if (shown !== select.value) reset();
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
    if (d.skipped) info.push("Skipped");
    else if (d.ok === false || d.failed) info.push("Failed");
    if (d.status) info.push("HTTP " + d.status);
    if (Number.isInteger(d.messages)) info.push(counts.format(d.messages) + " messages");
    if (Number.isInteger(d.unchanged)) {
      info.push(d.unchanged + " unchanged at start", d.changed + " new or changed after");
      if (d.removed) info.push(d.removed + " previous messages after that point");
    }
    if (d.outcome) info.push({plain: "Complete", checked: "Checked", error: "Error", stopped: "Stopped",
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
    pending = true;
    try {
      if (!trace.snapshot?.done) {
        const response = await fetch(W.StrataHostBase + "/replies/trace", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({id: trace.id, trace_key: trace.key}),
        });
        if (!response.ok) throw new Error(response.status === 404 ? "This trace expired or the host restarted." : "Could not read the trace.");
        trace.snapshot = await response.json();
      }
      if (trace.id !== shown || trace.chat !== chatNow() || !W.StrataSidebar.isOpen("modelvisualiser")) return;
      const data = trace.snapshot;
      if (Object.keys(data.memory).length) trace.memory = data.memory;
      const sample = trace.memory || {};
      readings.textContent = [
        data.engine === "polystrata" ? "PolyStrata" : "Strata",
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
        <label class="rt-mv__select">Chat request <select class="rt-f__sel"></select></label>
        <label class="rt-mv__capture"><input type="checkbox"> Capture payloads for new requests</label>
        <p class="rt-mv__meta">Payloads can include chat history, files and tool data. Capture is temporary and stays on the Alter host and this page.</p>
        <p class="rt-mv__meta" data-mv-status role="status"></p>
        <p class="rt-mv__meta" data-mv-memory></p>
        <ol class="rt-mv__steps" aria-label="Request timeline"></ol>
      </div>`;
      select = el.querySelector("select");
      capture = el.querySelector("input");
      trackStatus = el.querySelector("[data-mv-status]");
      readings = el.querySelector("[data-mv-memory]");
      timeline = el.querySelector("ol");
      select.addEventListener("change", () => { reset(); poll(); });
    },
    show() { poll(); clearInterval(timer); timer = setInterval(poll, 1200); },
    hide() { clearInterval(timer); },
  });

  W.AlterModelVisualiser = {
    capture: () => capture.checked,
    track(id, key, chat) {
      if (typeof id !== "string" || typeof key !== "string") return;
      traces.unshift({id, key, chat, at: Date.now()});
      traces.length = Math.min(traces.length, 12);
      refreshList();
      if (chat === chatNow()) { select.value = id; reset(); }
      if (W.StrataSidebar.isOpen("modelvisualiser")) poll();
    },
  };
})(window);
