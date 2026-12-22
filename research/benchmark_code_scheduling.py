"""Compare FIFO with foreground priority for queued Code turns on local Strata."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_long_session import WINDOWS, load_agent, packet


MARKER = "P03_FOREGROUND_OK"
BACKGROUND_COUNT = 60


def wait_until_queued(session, future, phase="Waiting for Qwen"):
    deadline = time.monotonic() + 10
    while not session.phase.startswith(phase):
        if future.done():
            future.result()
            raise ValueError(f"{session.id} finished before reaching the inference queue")
        if time.monotonic() >= deadline:
            raise ValueError(f"{session.id} did not reach the inference queue")
        time.sleep(0.01)


@contextmanager
def read_peaks(agent, enabled):
    peaks = {}
    if not enabled:
        yield peaks
        return
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            hardware = agent.usage.read_hardware(agent.STRATA + "/metrics")
            for resource, key in (("ram", "ram_used"), ("vram", "gpu_mem_used")):
                used = hardware.get(key)
                if type(used) in (int, float) and 0 <= used <= (1 << 63):
                    peaks[resource] = max(peaks.get(resource, 0), used)
            stop.wait(0.25)

    worker = threading.Thread(target=sample, daemon=True)
    worker.start()
    try:
        yield peaks
    finally:
        stop.set()
        worker.join(timeout=2)


def trial(agent, root, model, window, mode, pair, *, simulate_pressure=False):
    pressure_on = threading.Event()
    pressure_on.set()
    background_admitted = threading.Event()
    background_can_send = threading.Event()
    guard = agent.code_lane.MemoryGuard(lambda: {"ram_used": 93 if pressure_on.is_set() else 75, "ram_total": 100}, interval=0.1)
    queue = agent.code_lane.InferenceLane(memory=guard if simulate_pressure else None)
    order, queue_wait, memory_wait = [], {}, {}
    guarded = mode == "memory-guard"
    original_slot = agent.code_lane.slot

    @contextmanager
    def observe_slot(session, purpose):
        with original_slot(session, purpose):
            order.append(session.id)
            if simulate_pressure and not guarded and session.id == "background":
                background_admitted.set()
                if not background_can_send.wait(15):
                    raise ValueError("The foreground turn did not arrive while the background slot was occupied.")
            yield

    def event(rid, stage, name, **details):
        if stage == "inference_queue":
            queue_wait[rid] = details["secs"]
            memory_wait[rid] = details["memory_wait_s"]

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
            patch.object(agent.code_lane, "slot", observe_slot), \
            patch.dict(os.environ, {"ALTER_CODE_SCHEDULING": "priority" if guarded else mode,
                                    "ALTER_CODE_MEMORY_GUARD": "on" if guarded else "off"}), \
            patch.object(agent, "tools_for", return_value=[]), \
            patch.object(agent, "lessons_prompt", return_value=""), \
            patch.object(agent.usage, "event", side_effect=event), read_peaks(agent, simulate_pressure) as peaks, \
            ThreadPoolExecutor(max_workers=2) as pool:
        try:
            # Establish the same queued starting point in each comparison.
            with queue.acquire("current", priority=False, stopped=lambda: False, queued=lambda _: None):
                background_job = pool.submit(turn, background, background_prompt, 512)
                wait_until_queued(background, background_job)
                if not simulate_pressure:
                    queue.focus(foreground.id)
                    foreground_job = pool.submit(turn, foreground, foreground_prompt, 64)
                    wait_until_queued(foreground, foreground_job)
            if simulate_pressure:
                if guarded:
                    wait_until_queued(background, background_job, "Waiting for Qwen · memory pressure")
                elif not background_admitted.wait(10):
                    raise ValueError("The background turn did not get the free slot with the guard off.")
                queue.focus(foreground.id)
                foreground_job = pool.submit(turn, foreground, foreground_prompt, 64)
                if not guarded:
                    wait_until_queued(foreground, foreground_job)
                    background_can_send.set()
            fg, fg_calls, fg_finish, first = foreground_job.result()
        finally:
            if simulate_pressure:
                pressure_on.clear()
                queue.wake()
                background_can_send.set()
        bg, bg_calls, bg_finish, _ = background_job.result()

    foreground_first = guarded if simulate_pressure else mode == "priority"
    expected_order = ["foreground", "background"] if foreground_first else ["background", "foreground"]
    checks = {
        "dispatch_order": order == expected_order,
        "foreground_completed": fg == MARKER and not fg_calls and fg_finish != "length" and first is not None,
        "background_completed": [int(value) for value in re.findall(r"\d+", bg)] == list(range(1, BACKGROUND_COUNT + 1))
                                and not bg_calls and bg_finish != "length",
    }
    if simulate_pressure:
        checks["background_hold_applied"] = (memory_wait.get("background", 0) > 0) == guarded
    return {"pair": pair, "mode": mode, "verified": all(checks.values()), "checks": checks, "order": order,
            "foreground_first_output_s": round(first, 3) if first is not None else None,
            "foreground_queue_s": queue_wait.get("foreground", 0), "background_queue_s": queue_wait.get("background", 0),
            **({"background_memory_wait_s": memory_wait.get("background", 0), "peak_ram_bytes": peaks.get("ram"),
                "peak_vram_bytes": peaks.get("vram")} if simulate_pressure else {})}


def show(trials, simulate_pressure=False):
    columns = [("Foreground first output s", "foreground_first_output_s", 1), ("Foreground queue s", "foreground_queue_s", 1),
               ("Background queue s", "background_queue_s", 1)]
    if simulate_pressure:
        columns += [("Background memory wait s", "background_memory_wait_s", 1),
                    ("Peak RAM GiB", "peak_ram_bytes", 2**30), ("Peak VRAM GiB", "peak_vram_bytes", 2**30)]
    print("| Scheduling | Verified |" + "".join(f" {label} |" for label, _, _ in columns))
    print("| --- | ---: |" + " ---: |" * len(columns))
    for mode in ("priority", "memory-guard") if simulate_pressure else ("fifo", "priority"):
        runs = [row for row in trials if row["mode"] == mode]
        verified = [row for row in runs if row["verified"]]

        def median(key, scale):
            values = [row[key] for row in verified]
            return f"{statistics.median(values) / scale:.3f}" if values and all(v is not None for v in values) else "—"

        print(f"| {mode} | {len(verified)}/{len(runs)} |" + "".join(f" {median(key, scale)} |" for _, key, scale in columns))
    for row in trials:
        if not row["verified"]:
            failed = ", ".join(key for key, ok in row["checks"].items() if not ok)
            print(f"Pair {row['pair']}, {row['mode']}: {failed}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", choices=WINDOWS, default="256k")
    parser.add_argument("--pairs", type=int, choices=range(1, 6), default=2)
    parser.add_argument("--memory-test", action="store_true", help="Compare guard off and on using a simulated pressure signal")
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
            comparison = ("priority", "memory-guard") if args.memory_test else ("fifo", "priority")
            for pair in range(1, args.pairs + 1):
                modes = comparison if pair % 2 else comparison[::-1]
                for mode in modes:
                    print(f"Pair {pair}/{args.pairs} · {mode}", flush=True)
                    trials.append(trial(agent, root, model, window, mode, pair, simulate_pressure=args.memory_test))
                    if agent.model_info() != (model, window):
                        raise ValueError("The loaded model or window changed during the comparison.")
        with args.output.open("x", encoding="utf-8") as output:
            json.dump({"model": model, "window": window, "simulated_memory_pressure": args.memory_test, "trials": trials}, output, indent=2)
            output.write("\n")
        show(trials, args.memory_test)
        return not all(row["verified"] for row in trials)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Benchmark error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
