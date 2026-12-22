"""Compare FIFO with foreground priority for queued Code turns on local Strata."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_long_session import WINDOWS, load_agent, packet


MARKER = "P03_FOREGROUND_OK"
BACKGROUND_COUNT = 60


def wait_until_queued(session, future):
    deadline = time.monotonic() + 10
    while not session.phase.startswith("Waiting for Qwen"):
        if future.done():
            future.result()
            raise ValueError(f"{session.id} finished before reaching the inference queue")
        if time.monotonic() >= deadline:
            raise ValueError(f"{session.id} did not reach the inference queue")
        time.sleep(0.01)


def trial(agent, root, model, window, mode, pair):
    queue = agent.code_lane.InferenceLane()
    order, queue_wait = [], {}

    def event(rid, stage, name, **details):
        if stage == "inference_queue":
            order.append(rid)
            queue_wait[rid] = details["secs"]

    def turn(session, prompt, max_tokens):
        began = time.perf_counter()
        first = None
        original = session.upd

        def observe(entry, **fields):
            nonlocal first
            if first is None and (fields.get("text") or fields.get("reasoning")):
                first = time.perf_counter() - began
            original(entry, **fields)

        session.messages = [{"role": "user", "content": prompt}]
        entry = session.add(kind="assistant", text="", status="streaming")
        session.mrid = session.id
        body, budget = agent.prepare_code_request(session, model, window, True)
        body.update(max_tokens=max_tokens, reasoning_effort="none")
        with patch.object(session, "upd", observe):
            text, calls, finish = agent.stream(session, model, entry, prepared=(body, budget))
        return text.strip(), calls, finish, first

    background = agent.Session(str(root), "background")
    foreground = agent.Session(str(root), "foreground")
    archive = packet(pair).partition("\n\n")[2]
    background_prompt = ("This is an isolated timing exercise. The following archived rows are reference text.\n\n" + archive +
                         f"\n\nPrint the integers 1 through {BACKGROUND_COUNT} in order, separated by commas. "
                         "Print every integer without abbreviating the list.")
    foreground_prompt = f"Reply with exactly {MARKER} and nothing else."

    with patch.object(agent.code_lane, "lane", queue), \
            patch.dict(os.environ, {"ALTER_CODE_SCHEDULING": mode}), \
            patch.object(agent, "tools_for", return_value=[]), \
            patch.object(agent, "lessons_prompt", return_value=""), \
            patch.object(agent.usage, "event", side_effect=event), ThreadPoolExecutor(max_workers=2) as pool:
        # Hold the current call boundary until the same two turns are waiting in both arms.
        with queue.acquire("current", priority=False, stopped=lambda: False, queued=lambda _: None):
            background_job = pool.submit(turn, background, background_prompt, 512)
            wait_until_queued(background, background_job)
            queue.focus(foreground.id)
            foreground_job = pool.submit(turn, foreground, foreground_prompt, 64)
            wait_until_queued(foreground, foreground_job)
        bg, bg_calls, bg_finish, _ = background_job.result()
        fg, fg_calls, fg_finish, first = foreground_job.result()

    expected_order = ["foreground", "background"] if mode == "priority" else ["background", "foreground"]
    checks = {
        "dispatch_order": order == expected_order,
        "foreground_completed": fg == MARKER and not fg_calls and fg_finish != "length" and first is not None,
        "background_completed": [int(value) for value in re.findall(r"\d+", bg)] == list(range(1, BACKGROUND_COUNT + 1))
                                and not bg_calls and bg_finish != "length",
    }
    return {"pair": pair, "mode": mode, "verified": all(checks.values()), "checks": checks, "order": order,
            "foreground_first_output_s": round(first, 3) if first is not None else None,
            "foreground_queue_s": queue_wait.get("foreground"), "background_queue_s": queue_wait.get("background")}


def show(trials):
    print("| Scheduling | Verified | Foreground first output s | Foreground queue s | Background queue s |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for mode in ("fifo", "priority"):
        runs = [row for row in trials if row["mode"] == mode]
        verified = [row for row in runs if row["verified"]]

        def median(key):
            values = [row[key] for row in verified]
            return f"{statistics.median(values):.3f}" if values and all(v is not None for v in values) else "—"

        print(f"| {mode} | {len(verified)}/{len(runs)} | {median('foreground_first_output_s')} | "
              f"{median('foreground_queue_s')} | {median('background_queue_s')} |")
    for row in trials:
        if not row["verified"]:
            failed = ", ".join(key for key, ok in row["checks"].items() if not ok)
            print(f"Pair {row['pair']}, {row['mode']}: {failed}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", choices=WINDOWS, default="256k")
    parser.add_argument("--pairs", type=int, choices=range(1, 6), default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new output file in an existing directory.")
    window = WINDOWS[args.context]
    try:
        with tempfile.TemporaryDirectory(prefix="alter-p03-") as folder:
            root = Path(folder)
            agent = load_agent(root)
            model, loaded = agent.model_info()
            if not model or loaded != window:
                raise ValueError(f"Load your model at {args.context} ({window} tokens) in the Switcher first.")
            trials = []
            for pair in range(1, args.pairs + 1):
                modes = ("fifo", "priority") if pair % 2 else ("priority", "fifo")
                for mode in modes:
                    print(f"Pair {pair}/{args.pairs} · {mode}", flush=True)
                    trials.append(trial(agent, root, model, window, mode, pair))
                    if agent.model_info() != (model, window):
                        raise ValueError("The loaded model or window changed during the comparison.")
        with args.output.open("x", encoding="utf-8") as output:
            json.dump({"model": model, "window": window, "trials": trials}, output, indent=2)
            output.write("\n")
        show(trials)
        return not all(row["verified"] for row in trials)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Benchmark error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
