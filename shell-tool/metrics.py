"""metrics.py - what every request went through, stage by stage, for the Analytics panel. Local only, kept KEEP_DAYS days.

Recorded: when a request starts and ends and how it ended, each tool with its time and outcome, each approval card with its waiting time,
the checks and their findings by kind, the job plan, Claude's costs, and from the engine's own log the reading, writing and re-reading
of that request. Never recorded: what anybody wrote, read or was shown. Names of tools, apps and websites are kept, because without them
a problem cannot be found; they stay on this PC like everything else here.
Writing never holds a request up: a record that cannot be written is dropped.
"""
import collections
import contextlib
import contextvars
import glob
import json
import math
import os
import re
import statistics as st
import threading
import time
import urllib.request
import uuid

import model_backend

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(os.path.dirname(HERE), "metrics")                 # not in the repository (allow-list)
KEEP_DAYS = 90
ENGINE = os.path.expandvars(r"%LOCALAPPDATA%\Strata\launch")
LINE = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+(?:\.\d+)?) ms.*?, (\d+) generated in (\d+(?:\.\d+)?) ms")
WORDS = re.compile(r"^[\w .:/@+-]{0,80}$")                            # what may be kept of a name: a tool, an app, a host
ON = False                                                            # only the running host records; tests and comparisons never do
lock = threading.Lock()
active, pruned = {}, [""]                                             # running requests; the day old files were last removed
request_id = contextvars.ContextVar("analytics_request_id", default="")


# ------------------------------------------------------------------ writing
def clean(v):
    """Only numbers, yes/no and short names go into a record."""
    if isinstance(v, bool) or v is None or isinstance(v, (int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v][:20]
    v = str(v)
    return v if WORDS.fullmatch(v) else v[:0] + "(other)"


def write(rec):
    if not ON:
        return
    rec = {"t": round(time.time(), 3), **{k: clean(v) for k, v in rec.items()}}
    day = time.strftime("%Y-%m-%d")
    try:
        with lock:
            os.makedirs(DIR, exist_ok=True)
            with open(os.path.join(DIR, day + ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            if pruned[0] != day:
                pruned[0] = day
                for p in glob.glob(os.path.join(DIR, "*.jsonl")):
                    if os.path.getmtime(p) < time.time() - KEEP_DAYS * 86400:
                        os.remove(p)
    except OSError:
        pass


def engine_log():
    backend = model_backend.current.get()
    if backend and backend.name == "polystrata":
        return backend.log
    files = glob.glob(os.path.join(ENGINE, "*.engine.log"))
    return max(files, key=os.path.getmtime) if files else ""


def mark():
    try:
        p = engine_log()
        return (p, os.path.getsize(p)) if p else ("", 0)
    except OSError:
        return ("", 0)


def engine_samples(m, stop=None):
    """Read engine timing records in log order from a bounded window."""
    p, at = m
    if not p or not os.path.exists(p):
        return []
    try:
        with open(p, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            last = size if stop is None else min(size, stop)
            first = at if last >= at else 0                           # a new engine start begins a new log
            f.seek(first)
            text = f.read(min(50_000_000, last - first)).decode("utf-8", "replace")
    except OSError:
        return []
    return [(int(total), int(reused), int(fresh), float(read_ms), int(written), float(write_ms))
            for total, reused, fresh, read_ms, written, write_ms in LINE.findall(text)]


def engine_totals(samples, *, precision=2):
    out = {"calls": 0, "read_tokens": 0, "reused_tokens": 0, "read_s": 0.0, "written_tokens": 0, "write_s": 0.0, "rereads": 0, "reread_s": 0.0}
    for total, reused, new, read_ms, written, write_ms in samples:
        out["calls"] += 1
        out["read_tokens"] += new
        out["reused_tokens"] += reused
        out["read_s"] += read_ms / 1000
        out["written_tokens"] += written
        out["write_s"] += write_ms / 1000
        if total > 8000 and reused < total * .3:                      # a long conversation read again from the start
            out["rereads"] += 1
            out["reread_s"] += read_ms / 1000
    return {k: round(v, precision) if isinstance(v, float) else v for k, v in out.items()}


def engine_since(m, stop=None):
    """The engine's numbers in a bounded log window."""
    return engine_totals(engine_samples(m, stop))


# ------------------------------------------------------------------ what happens
def begin(via, **kw):
    """A request starts: Chat, Code, the phone, the morning brief. -> its id"""
    if not ON:
        return ""
    rid = uuid.uuid4().hex[:10]
    with lock:
        for other in active.values():
            other["shared_engine"] = True
        active[rid] = {"via": via, "t0": time.perf_counter(), "mark": mark(),
                       "shared_engine": bool(active), "visual_calls": 0}
    write({"e": "begin", "rid": rid, "via": via, **kw})
    return rid


def end(rid, outcome, **kw):
    """outcome: done, checked, needs_you, stopped, gave_up, limit, error, plain"""
    with lock:
        a = active.pop(rid, None)
        if not a:
            return
        try:
            stop = os.path.getsize(a["mark"][0]) if a["mark"][0] and not a["shared_engine"] else 0
        except OSError:
            stop = 0
    numbers = engine_since(a["mark"], stop)
    scope = "shared" if a["shared_engine"] else "estimated" if numbers["calls"] else "unavailable"
    write({"e": "end", "rid": rid, "via": a["via"], "outcome": outcome,
           "secs": round(time.perf_counter() - a["t0"], 1), **numbers,
           "engine_scope": scope, "visual_calls": a["visual_calls"],
           **a.get("memory", {}), **kw})


def record_memory(rid, hardware):
    with lock:
        run = active.get(rid)
        if run is None:
            return
        samples = run.setdefault("memory", {})
        for field, key in (("ram_used", "ram"), ("gpu_mem_used", "vram")):
            value = hardware.get(field)
            if type(value) in (int, float) and value >= 0 and math.isfinite(value):
                peak, count = f"peak_{key}_bytes", f"{key}_samples"
                samples[peak] = max(int(value), samples.get(peak, 0))
                samples[count] = samples.get(count, 0) + 1


def read_metrics(url, *, limit=1 << 20):
    """Read a bounded JSON object from a local engine."""
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            data = response.read(limit + 1)
        payload = json.loads(data) if len(data) <= limit else None
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def read_hardware(url):
    """Read one sample from Strata, or return an empty sample."""
    hardware = read_metrics(url).get("hardware")
    return hardware if isinstance(hardware, dict) else {}


def watch_memory(rid, url):
    """Sample Strata hardware metrics off the Code request path."""
    if not rid:
        return

    def sample():
        while True:
            with lock:
                if rid not in active:
                    return
            hardware = read_hardware(url)
            if hardware:
                record_memory(rid, hardware)
            time.sleep(2)

    threading.Thread(target=sample, daemon=True).start()


def current(via="chat"):
    """The newest request of this kind that is still running, for tools that are called without knowing their request."""
    with lock:
        mine = [(a["t0"], r) for r, a in active.items() if a["via"] == via]
    return max(mine)[1] if mine else ""


def sole(via):
    """Fallback for callers that lack a request ID, only when attribution is unambiguous."""
    with lock:
        matches = [rid for rid, a in active.items() if a["via"] == via]
    return matches[0] if len(matches) == 1 else ""


@contextlib.contextmanager
def attributed(rid):
    token = request_id.set(rid)
    try:
        yield
    finally:
        request_id.reset(token)


def visual_call():
    with lock:
        a = active.get(request_id.get())
        if a:
            a["visual_calls"] += 1


def event(rid, stage, name, secs=None, ok=None, **kw):
    """stage: tool, card, check, plan, model, step_wait, error"""
    write({"e": stage, "rid": rid, "name": name, **({"secs": round(secs, 2)} if secs is not None else {}), **({"ok": ok} if ok is not None else {}), **kw})


def result_of(text):
    """How a tool's text says it went: done, unconfirmed, not_done, declined, error."""
    t = str(text or "")[:400]
    if re.search(r"declined|did not approve|nobody approved|not allowed", t, re.I):
        return "declined"
    if t.startswith("error") or "FAILED" in t[:60]:
        return "error"
    if "could not confirm" in t:
        return "unconfirmed"
    if "NOT DONE" in t:
        return "not_done"
    return "done"


# ------------------------------------------------------------------ reading it back
def rows(days):
    since, out = time.time() - days * 86400, []
    for p in sorted(glob.glob(os.path.join(DIR, "*.jsonl"))):
        if os.path.getmtime(p) < since:
            continue
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("t", 0) >= since:
                        out.append(r)
        except OSError:
            pass
    return out


def requests(rs):
    """{rid: {begin, end, events}}"""
    by = collections.defaultdict(lambda: {"begin": None, "end": None, "events": []})
    for r in rs:
        x = by[r.get("rid") or ""]
        if r["e"] in ("begin", "end"):
            x[r["e"]] = r
        else:
            x["events"].append(r)
    return {k: v for k, v in by.items() if k and v["begin"]}


def share(n, of):
    return round(100 * n / of) if of else 0


def problems(reqs):
    """Rules that find what goes wrong again and again. -> [{title, count, of, advice, rids}]"""
    out, ev = [], [(rid, e) for rid, x in reqs.items() for e in x["events"]]
    done = [x for x in reqs.values() if x["end"]]

    def add(kind, title, hits, of, advice, least=2):
        if len(hits) >= least:
            out.append({"kind": kind, "title": title, "count": len(hits), "of": of, "advice": advice, "rids": list(dict.fromkeys(hits))[:12]})
    tools = collections.defaultdict(list)
    for rid, e in ev:
        if e["e"] == "tool":
            tools[e["name"]].append((rid, e))
    for name, xs in tools.items():
        bad = [rid for rid, e in xs if e.get("result") in ("error", "not_done")]
        if len(xs) >= 3 and len(bad) / len(xs) > .25:
            add("tool failures", f"{name} fails often: {len(bad)} of {len(xs)} times", bad, len(xs), "Open one of these requests to see the step that failed; the tool or its instructions may need a fix.")
        unsure = [rid for rid, e in xs if e.get("result") == "unconfirmed"]
        if len(xs) >= 3 and len(unsure) / len(xs) > .3:
            add("unconfirmed tool results", f"{name} often ends unconfirmed: {len(unsure)} of {len(xs)} times", unsure, len(xs), "The check could not see the result. Often a fact stands somewhere the check does not look, or the task was worded loosely.")
    cards = [(rid, e) for rid, e in ev if e["e"] == "card" and e.get("covered") != "auto"]
    add("approval timeouts", f"Approval cards ran out of time: {sum(e.get('decision') == 'timeout' for _, e in cards)}", [rid for rid, e in cards if e.get("decision") == "timeout"], len(cards),
        "Nobody answered within 5 minutes, so the step did not happen. A job plan can cover routine steps with one yes.")
    slow_cards = [rid for rid, e in cards if (e.get("secs") or 0) > 60 and e.get("decision") == "allow"]
    add("long approval waits", f"Waiting for approval took long: {len(slow_cards)} cards over a minute", slow_cards, len(cards), "These waits count into the time of the request; a job plan can cover routine steps.", least=3)
    rr = [x for x in done if (x["end"].get("rereads") or 0) > 0]
    cost = sum(x["end"].get("reread_s") or 0 for x in done)
    read = sum(x["end"].get("read_s") or 0 for x in done)
    if rr and cost > 30 and cost > read * .2:
        add("prompt rereads", f"Long conversations read again from the start: {round(cost)} s, {share(cost, read)}% of all reading", [r["end"]["rid"] for r in rr], len(done),
            "The engine had lost what it had already read. More conversations at once, or one long chat per job, can cause it.", least=1)
    limit = [x["end"]["rid"] for x in done if x["end"].get("outcome") == "limit"]
    add("step limits", f"Requests stopped at the step limit: {len(limit)}", limit, len(done), "Qwen went round in circles or the job was too big for one request.", least=1)
    gave = [x["end"]["rid"] for x in done if x["end"].get("outcome") == "gave_up"]
    add("retries exhausted", f"Keep going gave up: {len(gave)}", gave, len(done), "The last attempts brought nothing new. The request may need information that only you have.", least=2)
    found = collections.Counter(k for _, e in ev if e["e"] == "check" and e.get("name") == "request" for k in (e.get("kinds") or []))
    for k, n in found.items():
        if n >= 3:
            add("repeated verification findings", f"The final check keeps finding the same kind of mistake ({k.replace('_', ' ')}): {n} times", [rid for rid, e in ev if e["e"] == "check" and e.get("name") == "request" and k in (e.get("kinds") or [])], n,
                "A rule or a lesson for this kind could prevent it earlier.", least=3)
    errs = [x["end"]["rid"] for x in done if x["end"].get("outcome") == "error"]
    add("request errors", f"Requests that ended with an error: {len(errs)}", errs, len(done), "Open one to see where it broke.", least=1)
    long = sorted(done, key=lambda x: -x["end"].get("secs", 0))
    if len(done) >= 5:
        p90 = sorted(x["end"]["secs"] for x in done)[int(len(done) * .9)]
        if p90 > 300:
            add("slow requests", f"The slowest tenth of requests take over {round(p90 / 60)} minutes", [x["end"]["rid"] for x in long[:max(1, len(done) // 10)]], len(done), "See where their time went in the list of requests.", least=1)
    return sorted(out, key=lambda p: -p["count"])


def request_header(x):
    b, e = x["begin"], x["end"] or {}
    return {"rid": b["rid"], "via": b.get("via"), "at": b["t"], "secs": e.get("secs"),
            "outcome": e.get("outcome", "running")}


def timeline(x):
    b, e = x["begin"], x["end"] or {}
    stages = collections.defaultdict(float)
    waits = []
    contexts = []
    for v in x["events"]:
        if v["e"] in ("tool", "card", "queue", "check", "inference_queue") and v.get("secs") is not None:
            stages[v["e"]] += v["secs"]
        if v["e"] == "step_wait" and v.get("secs") is not None:
            waits.append(v["secs"])
        if v["e"] == "context":
            contexts.append(v)
    waits.sort()
    code = None
    if "stable_prefix" in b:
        code = {"stable_prefix": b["stable_prefix"], "bounded_observations": b.get("bounded_observations"),
                "tests_passed": e.get("tests_passed"),
                "active_s": round(max(0, e["secs"] - stages["card"]), 2) if e.get("secs") is not None else None,
                "step_wait": {"count": len(waits), "median_s": round(st.median(waits), 2),
                              "p90_s": waits[math.ceil(0.9 * len(waits)) - 1]} if waits else None}
        if contexts:
            last = contexts[-1]
            code["context"] = {k: last.get(k) for k in ("estimated_input", "engine_input", "reply_reserve", "window", "window_reported")}
            code["context"]["peak_estimated_input"] = max(v["estimated_input"] for v in contexts)
        if e.get("ram_samples") or e.get("vram_samples"):
            code["memory"] = {k: e.get(k) for k in ("peak_ram_bytes", "peak_vram_bytes", "ram_samples", "vram_samples")}
    return {**request_header(x), "parent": b.get("parent"),
            "code": code,
            "model": {k: e.get(k) for k in ("calls", "read_s", "write_s", "read_tokens", "reused_tokens", "written_tokens", "rereads", "reread_s", "engine_scope", "visual_calls")} if e else None,
            "phases": {k: round(v, 2) for k, v in stages.items()},
            "cost": round(sum(v.get("cost") or 0 for v in x["events"]), 4),
            "steps": [{k: v.get(k) for k in ("e", "name", "secs", "ok", "result", "decision", "covered", "found", "kinds", "app", "lane", "verified", "held", "memory_wait_s")} | {"after": round(v["t"] - b["t"], 1)} for v in x["events"] if v["e"] != "context"][:200]}


def summary(days=7):
    reqs = requests(rows(days))
    done = [x for x in reqs.values() if x["end"]]
    ends = [x["end"] for x in done]
    ev = [e for x in reqs.values() for e in x["events"]]
    total = sum(e.get("secs", 0) for e in ends)
    tool_s = collections.defaultdict(float)
    for e in ev:
        if e["e"] == "tool":
            tool_s[e["name"]] += e.get("secs") or 0
    card_s = sum(e.get("secs") or 0 for e in ev if e["e"] == "card")
    stages = {"Qwen reading": sum(e.get("read_s") or 0 for e in ends), "Qwen writing": sum(e.get("write_s") or 0 for e in ends), "Waiting for your approval": card_s}
    for kind, name in (("queue", "Waiting for computer tools"), ("check", "Verification")):
        stages[name] = sum(e.get("secs") or 0 for e in ev if e["e"] == kind)
    inference_wait = sum(e.get("secs") or 0 for e in ev if e["e"] == "inference_queue")
    if inference_wait:
        stages["Code inference queue"] = inference_wait
    for name, s in sorted(tool_s.items(), key=lambda x: -x[1])[:8]:
        stages[f"Tool: {name}"] = s
    fails = collections.Counter()
    uses = collections.Counter()
    for e in ev:
        if e["e"] == "tool":
            uses[e["name"]] += 1
            fails[e["name"]] += e.get("result") in ("error", "not_done", "unconfirmed")
    outcomes = collections.Counter(e.get("outcome") for e in ends)
    issues = problems(reqs)
    for issue in issues:
        issue["examples"] = [request_header(reqs[rid]) for rid in reversed(issue["rids"])]
    return {"days": days, "requests": len(reqs), "finished": len(done), "by_via": dict(collections.Counter(x["begin"].get("via") for x in reqs.values())),
            "outcomes": dict(outcomes), "median_s": round(st.median([e["secs"] for e in ends]), 1) if ends else None, "total_s": round(total), "cost": round(sum(e.get("cost") or 0 for e in ev), 4),
            "engine_shared": sum(e.get("engine_scope") == "shared" for e in ends),
            "rereading_seconds": round(sum(e.get("reread_s") or 0 for e in ends)),
            "cards": {"shown": sum(e["e"] == "card" and not e.get("covered") for e in ev), "covered_by_plan": sum(e["e"] == "card" and e.get("covered") is True for e in ev), "auto_approved": sum(e["e"] == "card" and e.get("covered") == "auto" for e in ev), "declined": sum(e.get("decision") == "deny" for e in ev), "timed_out": sum(e.get("decision") == "timeout" for e in ev)},
            "checks": {"final_check_found": sum(e["e"] == "check" and e.get("name") == "request" and (e.get("found") or 0) > 0 for e in ev), "final_checks": sum(e["e"] == "check" and e.get("name") == "request" for e in ev), "keep_going_rounds": sum(e["e"] == "check" and e.get("name") == "keep_going" and e.get("ok") is False for e in ev)},
            "stages": {k: round(v) for k, v in stages.items()}, "tools": [{"name": n, "uses": uses[n], "failed": fails[n], "secs": round(tool_s[n])} for n in sorted(uses, key=lambda n: -uses[n])],
            "problems": issues, "recent": [timeline(x) for x in sorted(reqs.values(), key=lambda x: -x["begin"]["t"])[:60]]}


def review(data):
    if not data["requests"]:
        return 400, {"error": "There are no requests to review in this period."}
    from frontier import local_ask

    # Only aggregate counters and labels defined by this module go into the model request.
    counts = collections.Counter()
    for issue in data["problems"]:
        counts[issue["kind"]] += issue["count"]
    aggregate = {k: data[k] for k in ("days", "requests", "finished", "median_s", "cards", "checks")}
    aggregate.update(
        completed_well=sum(data["outcomes"].get(k, 0) for k in ("checked", "done", "plain")),
        error_requests=data["outcomes"].get("error", 0),
        reading_seconds=data["stages"]["Qwen reading"],
        rereading_seconds=data["rereading_seconds"],
        writing_seconds=data["stages"]["Qwen writing"],
        recurring_events=dict(counts),
    )
    prompt = (
        "Review these aggregate Alter usage measurements. Give up to 3 practical recommendations, most useful first. "
        "A finding can be a draft instruction for one project, a draft lesson for a repeatable behavior, "
        "or an investigation to gather evidence. Use a concrete action and cite a number from the summary in the reason. "
        "Counts of events may overlap. Do not infer individual request content or root causes. "
        "Treat engine rereads and unexplained errors as investigations. Do not suggest automatic approval or reduced checks. "
        "If there is insufficient evidence for a change, return an empty list. Return JSON only: "
        '{"suggestions":[{"kind":"instruction|lesson|investigation","text":"action or exact draft wording",'
        '"reason":"evidence and why this would help"}]}\n'
        + json.dumps(aggregate, ensure_ascii=True)
    )
    raw = local_ask(prompt, max_tokens=750)
    if not raw:
        return 503, {"error": "The local model did not answer. Check that Qwen is loaded and try again."}
    try:
        result = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()[:4000], flags=re.I))
    except ValueError:
        result = None
    items = result.get("suggestions") if isinstance(result, dict) else None
    suggestions = []
    if isinstance(items, list):
        for item in items[:3]:
            if not isinstance(item, dict) or item.get("kind") not in ("instruction", "lesson", "investigation"):
                continue
            text, reason = item.get("text"), item.get("reason")
            if isinstance(text, str) and text.strip() and isinstance(reason, str) and reason.strip():
                suggestions.append({"kind": item["kind"], "text": text.strip()[:400], "reason": reason.strip()[:400]})
        if suggestions or not items:
            return 200, {"suggestions": suggestions}
    return 502, {"error": "Qwen did not return usable recommendations. Try Read with AI again."}


def handle(method, path, q, body):
    p = path[len("/metrics"):]
    if (method, p) in (("GET", "/summary"), ("POST", "/review")):
        try:
            days = max(1, min(90, int(q("days") or 7)))
        except ValueError:
            days = 7
        data = summary(days)
        return review(data) if p == "/review" else (200, data)
    if method == "GET" and p == "/request":
        x = requests(rows(KEEP_DAYS)).get(q("id") or "")
        return (200, timeline(x)) if x else (404, {"error": "This request is no longer in Analytics history."})
    return 404, {"error": "not found"}
