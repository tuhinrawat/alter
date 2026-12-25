"""Compare project-picker mockups through the local Strata chat completions API."""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shell-tool"))
from mockup_browser import MAX_HTML, inspect, layout_result

MODES = ("baseline", "guided", "reviewed")
PROMPT = r"""Create an interactive, responsive project picker mockup for a coding assistant with desktop and phone layouts.
Include Recent projects (Alter and Design System), Browse folders (Assets, Experiments, Research), and Clone from GitHub with a URL field.
Use an accessible text input labeled Search folders and exact accessible names for the listed project and folder buttons.
Filtering folders should hide nonmatches. Clicking a folder selects it. Use this path when Research is selected:
F:\Workspace\Long Project Name\Design Research\Prototype Files\Research
Provide an Open project button. When clicked with Research selected, show visible text 'Opened Research'.
Clone and Open are simulated. Use fixture data and a single HTML document with inline CSS and JavaScript. Show it with show_page."""
SYSTEM = ("You are Alter Chat. Use show_page to show a mockup live in Preview. "
          "Give a complete HTML page. Keep code out of the chat reply.")
TOOL = {"type": "function", "function": {"name": "show_page", "description": "Show a complete HTML mockup in Preview.",
        "parameters": {"type": "object", "required": ["title", "html"], "properties": {
            "title": {"type": "string"}, "html": {"type": "string"},
            "device": {"type": "string", "enum": ["desktop", "phone"]},
            "review": {"type": "boolean", "description": "Check at desktop and phone widths."},
            "review_action": {"type": "object", "required": ["button", "expected_text"],
                              "properties": {"button": {"type": "string"}, "expected_text": {"type": "string"}}}}}}}
HTTP = build_opener(ProxyHandler({}))


def guide():
    source = (ROOT / "ui-patch/richtext-live.js").read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(source.split("const MOCKUP_GUIDE = ", 1)[1])[0]


def request(base, route, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base + route, data=data, headers={"Content-Type": "application/json"})
    with HTTP.open(req, timeout=480 if data else 5) as response:
        return json.load(response)


def project_picker(page):
    from playwright.sync_api import Error

    checks = {}
    for label in ("Recent projects", "Browse folders", "Clone from GitHub"):
        checks[label.lower().replace(" ", "_")] = page.get_by_text(label, exact=True).first.is_visible()
    checks["recent_projects_listed"] = all(page.get_by_role("button", name=name, exact=True).first.is_visible()
                                          for name in ("Alter", "Design System"))
    checks["clone_url_field"] = page.locator("input[type=url]").first.is_visible()
    search = page.get_by_role("searchbox", name="Search folders", exact=True).or_(
        page.get_by_role("textbox", name="Search folders", exact=True))
    research = page.get_by_role("button", name="Research", exact=True)
    assets = page.get_by_role("button", name="Assets", exact=True)
    checks.update(folder_filter=False, selection_path=False, open_project=False)
    try:
        assets_visible = assets.is_visible()
        search.fill("Rese")
        checks["folder_filter"] = assets_visible and research.is_visible() and not assets.is_visible()
        research.click()
        path = page.get_by_text(r"F:\Workspace\Long Project Name\Design Research\Prototype Files\Research", exact=True)
        checks["selection_path"] = any(node.is_visible() for node in path.all())
        page.get_by_role("button", name="Open project", exact=True).click()
        checks["open_project"] = page.get_by_text("Opened Research", exact=True).first.is_visible()
    except Error:
        pass
    return checks


def model_page(base, model, messages, seed, max_tokens):
    started = time.perf_counter()
    reply = request(base, "/v1/chat/completions", {
        "model": model, "messages": messages, "tools": [TOOL], "stream": False,
        "temperature": 0.7, "top_p": 0.9, "seed": seed, "max_tokens": max_tokens})
    seconds = round(time.perf_counter() - started, 3)
    choice = reply["choices"][0]
    message = choice["message"]
    calls = [call for call in message.get("tool_calls") or [] if call["function"]["name"] == "show_page"]
    if len(calls) != 1:
        raise ValueError(f"Expected one show_page call. Received {len(calls)} (finish: {choice['finish_reason']}).")
    call = calls[0]
    args = json.loads(call["function"]["arguments"])
    html = args.get("html")
    if not isinstance(html, str) or not re.search(r"<html(?:\s|>)", html, re.I) or len(html.encode()) > MAX_HTML:
        raise ValueError("show_page did not return a complete HTML document within the limit.")
    message = {"role": "assistant", "content": message.get("content") or "", "tool_calls": [call]}
    return html, message, call, {"seconds": seconds, "usage": reply.get("usage")}


def evaluate(html, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "mockup.html").write_text(html, encoding="utf-8")
    from playwright.sync_api import Error

    try:
        return inspect(html, screenshot_dir=folder, picker=project_picker)
    except Error as exc:
        raise RuntimeError(f"Browser check failed: {exc}") from exc


def run_case(base, model, mode, trial, seed, max_tokens, folder):
    guidance = guide()
    prompt = PROMPT
    if mode != "baseline":
        prompt += "\n\n[Alter mockup guidance] " + guidance["design"] + " " + guidance["picker"]
    if mode == "reviewed":
        prompt += " " + guidance["review"]
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    started = time.perf_counter()
    result = {"mode": mode, "trial": trial, "seed": seed, "model_calls": []}
    try:
        html, message, call, metrics = model_page(base, model, messages, seed, max_tokens)
        result["model_calls"].append(metrics)
        result["initial"] = evaluate(html, folder / "initial")
        result["final"] = result["initial"]
        if mode == "reviewed":
            result["feedback"] = layout_result(result["initial"], interactive=True)
            problems = any(not passing(row) for row in result["initial"].values())
            if problems:
                followup = messages + [message, {"role": "tool", "tool_call_id": call["id"], "name": "show_page",
                    "content": result["feedback"] + " Fix the reported issues with one complete replacement using show_page."}]
                html, _, _, metrics = model_page(base, model, followup, seed, max_tokens)
                result["model_calls"].append(metrics)
                result["final"] = evaluate(html, folder / "revision")
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
        result["error"] = str(exc)
    result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    return result


def passing(row):
    return (not any(row[key] for key in ("overflow_px", "outside_controls", "script_error", "no_content"))
            and all(row["project_picker"].values()))


def summarize(rows):
    print("| Approach | Completed | Desktop passed | Phone passed | Median model s | Median total s |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for mode in MODES:
        cases = [row for row in rows if row["mode"] == mode]
        completed = [row for row in cases if "final" in row and "error" not in row]
        scores = [sum(passing(row["final"][device]) for row in completed) for device in ("desktop", "phone")]
        model_s = [sum(call["seconds"] for call in row["model_calls"]) for row in completed]
        elapsed = [row["elapsed_seconds"] for row in completed]
        print(f"| {mode} | {len(completed)}/{len(cases)} | {scores[0]}/{len(cases)} | {scores[1]}/{len(cases)} | "
              + (f"{statistics.median(model_s):.2f} | {statistics.median(elapsed):.2f} |" if completed else "— | — |"))
    print("Score screenshots for visual hierarchy and consistency separately. Automated pass includes layout and picker interactions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8080")
    parser.add_argument("--context", type=int, default=262144)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-tokens", type=int, default=12000)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.base.rstrip("/")
    url = urlsplit(base)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost") or url.username or url.path or url.query or url.fragment:
        parser.error("--base must be a loopback HTTP server URL without /v1.")
    if args.trials < 1 or args.max_tokens < 1:
        parser.error("--trials and --max-tokens must be positive.")
    try:
        health = request(base, "/health")
        model = health.get("model", "")
        canonical = re.sub(r"[^a-z0-9]", "", str(model).lower())
        if health.get("loaded") is False or "qwen435ba3b" not in canonical or "compact" not in canonical:
            parser.error(f"Load Qwen4-35B-A3B Compact in Strata. /health reported {model!r}.")
        if int(health.get("max_context", 0)) != args.context:
            parser.error(f"Expected context {args.context}. /health reported {health.get('max_context')!r}.")
        inspect("<!doctype html><html><body>Browser ready</body></html>")
        args.output.mkdir(parents=True, exist_ok=False)
    except Exception as exc:
        parser.exit(2, f"Preflight failed: {exc}\n")
    rows = []
    report = {"model": model, "context": args.context, "base": base, "max_tokens": args.max_tokens,
              "prompt": PROMPT, "results": rows}
    for trial in range(1, args.trials + 1):
        offset = (trial - 1) % len(MODES)
        for mode in MODES[offset:] + MODES[:offset]:
            print(f"Trial {trial}/{args.trials} | {mode}", flush=True)
            result = run_case(base, model, mode, trial, args.seed + trial - 1, args.max_tokens,
                              args.output / f"{trial:02d}-{mode}")
            rows.append(result)
            if "error" in result:
                print(result["error"], flush=True)
            (args.output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    summarize(rows)
    print(f"Report: {args.output / 'results.json'}")
    return int(any("error" in row for row in rows))


if __name__ == "__main__":
    sys.exit(main())
