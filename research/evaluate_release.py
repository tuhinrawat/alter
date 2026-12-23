"""P05: record a Windows release check and optionally compare it with a saved baseline."""

import argparse
from datetime import datetime, timezone
import json
import math
import os
import platform
from pathlib import Path
import re
import statistics
import subprocess
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate_local as local
from benchmark_long_session import BASE, COMPACTION_CASE, WINDOWS


SUITE = "alter-release-v1"
FIXTURE_SCOPE = {
    "metrics": "Code", "coding": "Code", "project_search": "Project search", "project_file_search": "Files panel", "pc_file_search": "PC file search",
    "project_commands": "Code", "git_review": "Code", "managed_jobs": "Code", "staged_verification": "Code", "terminal_results": "Code", "tool_observations": "Code", "prompt_prefix": "Code", "context_budget": "Code",
    "browser_sources": "Browser", "long_session_benchmark": "Code", "code_scheduling": "Code", "session_recovery": "Code", "request_recovery": "Code", "browser": "Browser",
    "windows_apps": "Windows apps", "research_checks": "Research", "research_sources": "Research",
    "design_preview": "Design", "frontier_handoff": "Frontier", "deployment": "Deployment", "release_evaluation": "Release harness",
}
MANUAL_LIVE = {
    "Project search": "Representative live project search is pending.",
    "PC file search": "Representative live Windows file search is pending.",
    "Browser": "Run a separately selected local browser workload.",
    "Windows apps": "Run the disposable Windows test app separately.",
    "Research": "A live research workload with verified sources is pending.",
    "Design": "A scored design and rendered interaction trial is pending.",
    "Frontier": "Run separately with an approved provider and budget.",
}
LIVE_CODE = {"compaction": "Compaction and repair", "code_scheduling": "Code priority", "memory_guard": "Memory guard"}
FAILURES = {"failed", "timeout", "interrupted"}


def fixture_result(name, item):
    result = {**item, "workflow": FIXTURE_SCOPE[name], "kind": "fixture"}
    output = result.get("output", "")
    ran = re.search(r"^Ran (\d+) tests? in ", output, re.M)
    skipped = re.search(r"\bskipped=(\d+)", output)
    total = int(ran[1]) if ran else 0
    result["tests_run"] = max(0, total - (int(skipped[1]) if skipped else 0))
    result["config"] = {"script": item["fixture"], "cases": item["cases"], "tests_run": result["tests_run"]}
    if result["status"] == "passed" and not result["tests_run"]:
        result.update(status="unverified", reason="No executed unittest cases were reported.")
    return result


def loaded_model():
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=4) as response:
            health = json.loads(response.read(128_000))
        return str(health["model"] or ""), int(health["max_context"])
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return "", 0


def status_line(key, status, reason="", **details):
    return {"workload": key, "workflow": "Code", "kind": "live", "status": status, "reason": reason, **details}


def validated_checks(checks):
    return isinstance(checks, dict) and bool(checks) and all(value is True for value in checks.values())


def code_evidence(key, data, model, window):
    """Check the harness contract before treating timings as measurements."""
    if data.get("model") != model or data.get("context" if key == "compaction" else "window") != window:
        raise ValueError("The harness reported a different model or context window.")
    if key == "compaction":
        if (data.get("case"), data.get("variant"), data.get("start")) != (COMPACTION_CASE, "optimized", "warm"):
            raise ValueError("Unexpected compaction experiment settings.")
        checks = {**data["policy_checks"], **data["evidence"]}
        metrics = data["metrics"]
        return {
            "verified": data["verified"] is True and validated_checks(data["policy_checks"]) and validated_checks(data["evidence"]),
            "config": {"model": model, "window": window, "case": data["case"], "start": data["start"], "fast_mode": data["fast_mode"],
                       **({"compact_verification": True} if data.get("compact_verification") else {})},
            "acceptance": checks, "metric_name": "Resume s", "measurement": metrics.get("resume_s"),
            "measurements": {field: metrics.get(field) for field in ("compaction_s", "follow_up_s", "peak_ram_bytes", "peak_vram_bytes")},
        }

    pressure = key == "memory_guard"
    if data.get("simulated_memory_pressure") is not pressure:
        raise ValueError("Unexpected memory-pressure test setting.")
    modes = ("priority", "memory-guard") if pressure else ("fifo", "priority")
    trials = data["trials"]
    if sorted((row["pair"], row["mode"]) for row in trials) != sorted((pair, mode) for pair in (1, 2) for mode in modes):
        raise ValueError("The harness did not report both variants in both pairs.")
    target = [row for row in trials if row["mode"] == modes[-1]]

    def median(name):
        values = [row.get(name) for row in target]
        return statistics.median(values) if all(type(value) in (int, float) for value in values) else None

    checks = {f"pair_{row['pair']}_{row['mode']}": row["verified"] is True and validated_checks(row["checks"])
              for row in trials}
    return {"verified": all(checks.values()), "acceptance": checks,
            "config": {"model": model, "window": window, "modes": list(modes), "pairs": 2, "simulated_memory_pressure": pressure},
            "metric_name": "Foreground first output s", "measurement": median("foreground_first_output_s"),
            "measurements": {name: median(name) for name in ("foreground_queue_s", "background_queue_s", "background_memory_wait_s",
                                                              "peak_ram_bytes", "peak_vram_bytes")}}


def run_live_code(directory, context, model, timeout, revision):
    window = WINDOWS[context]
    commands = {
        "compaction": ("benchmark_long_session.py", "run", "--experiment", "compaction", "--variant", "optimized", "--start", "warm"),
        "code_scheduling": ("benchmark_code_scheduling.py", "--pairs", "2"),
        "memory_guard": ("benchmark_code_scheduling.py", "--pairs", "2", "--memory-test"),
    }
    env = {**os.environ, "ALTER_FAST": "0", "ALTER_CRITIC_EVERY": "0", "ALTER_CODE_SCHEDULING": "off",
           "ALTER_CODE_MEMORY_GUARD": "off", "ALTER_CODE_COMPACT_VERIFICATION": "off"}
    for key, (script, *arguments) in commands.items():
        if loaded_model() != (model, window):
            yield status_line(key, "unverified", "The loaded model or context changed during the release check.")
            continue
        output = directory / f"{key}.json"
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve().with_name(script)),
                   *arguments, "--context", context, "--output", str(output)]
        print(f"Live Code: {LIVE_CODE[key]}", flush=True)
        try:
            proc = subprocess.run(command, cwd=local.ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, check=False)
        except subprocess.TimeoutExpired as error:
            output_tail = ((error.stdout or b"") + (error.stderr or b"")).decode("utf-8", errors="replace")[-6000:]
            yield status_line(key, "timeout", f"The live workload exceeded {timeout:g} seconds.", output=output_tail)
            continue
        except KeyboardInterrupt:
            yield status_line(key, "interrupted", "The live workload was stopped.")
            raise
        details = {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr)[-6000:]}
        if not output.is_file():
            yield status_line(key, "unverified", "The harness did not write a result.", **details)
            continue
        details["evidence_file"] = output.name
        try:
            raw = json.loads(output.read_text(encoding="utf-8"))
            if key == "compaction" and raw.get("revision") != revision:
                raise ValueError("The compaction evidence was recorded at a different revision.")
            details.update(code_evidence(key, raw, model, window))
        except (ValueError, KeyError, AttributeError, TypeError) as error:
            yield status_line(key, "unverified", f"Invalid benchmark evidence: {error}", **details)
            continue
        if loaded_model() != (model, window):
            yield status_line(key, "unverified", "The model or context changed after the workload.", **details)
        elif details["verified"] and proc.returncode == 0:
            yield status_line(key, "passed", **details)
        else:
            yield status_line(key, "failed", "The harness did not verify the expected outcome.", **details)


def match_key(row):
    return row["kind"], row["workload"]


def difference(before, after, key, scale=1):
    before_value, after_value = before.get(key), after.get(key)
    if type(before_value) in (int, float) and type(after_value) in (int, float):
        return round((after_value - before_value) / scale, 3)
    return None


def compare_reports(baseline, candidate):
    if baseline["suite"] != candidate["suite"]:
        raise ValueError("Use baseline and candidate reports from the same suite version.")
    previous = {match_key(row): row for row in baseline["results"]}
    changes = []
    for row in candidate["results"]:
        before = previous.get(match_key(row))
        before_status = before["status"] if before else "missing"
        matched = bool(before and before.get("config") and before["config"] == row.get("config")
                       and baseline["runtime"] == candidate["runtime"])
        field = "seconds" if row["kind"] == "fixture" else "measurement"
        safe = matched and before_status == row["status"] == "passed"

        earlier = before or {}
        prior_metrics, metrics = earlier.get("measurements", {}), row.get("measurements", {})
        changes.append({"kind": row["kind"], "workload": row["workload"], "baseline": before_status, "candidate": row["status"],
                        "matched_setup": matched, "delta_s": difference(earlier, row, field) if safe else None,
                        "delta_ram_gib": difference(prior_metrics, metrics, "peak_ram_bytes", 2**30) if safe else None,
                        "delta_vram_gib": difference(prior_metrics, metrics, "peak_vram_bytes", 2**30) if safe else None,
                        "regression": matched and before_status == "passed" and row["status"] in FAILURES,
                        "metric_name": "Fixture runtime s" if field == "seconds" else row.get("metric_name")})
    return changes


def fmt(value):
    return f"{value:.3f}" if type(value) in (int, float) else "—"


def markdown(evidence):
    rows = evidence["results"]
    lines = ["# Alter release evaluation", "", f"Revision `{evidence['revision']}` · {evidence['runtime']['platform']} · "
             f"Python {evidence['runtime']['python']} · {evidence['suite']}", "",
             "## Regression fixtures", "", "| Workflow | Fixture | Result | Tests run | Runtime s |",
             "| --- | --- | --- | ---: | ---: |"]
    for row in rows:
        if row["kind"] == "fixture":
            lines.append(f"| {row['workflow']} | `{row['workload']}` | {row['status']} | {row['tests_run']} | {fmt(row.get('seconds'))} |")
    lines += ["", "## Live workloads", "", "| Workflow | Workload | Result | Primary measure | Seconds | Peak RAM GiB | Peak VRAM GiB |",
              "| --- | --- | --- | --- | ---: | ---: | ---: |"]
    for row in rows:
        if row["kind"] == "live":
            metrics = row.get("measurements", {}) if row["status"] == "passed" else {}
            ram, vram = (metrics.get(name) for name in ("peak_ram_bytes", "peak_vram_bytes"))
            value = row.get("measurement") if row["status"] == "passed" else None
            lines.append(f"| {row['workflow']} | {LIVE_CODE.get(row['workload'], row['workload'])} | {row['status']} | "
                         f"{row.get('metric_name', '—')} | {fmt(value)} | {fmt(ram / 2**30 if ram is not None else None)} | "
                         f"{fmt(vram / 2**30 if vram is not None else None)} |")
    lines += ["", "Fixture time measures the test runner. Live metrics come from verified cases. The memory-guard case uses a simulated pressure signal."]
    reasons = [row for row in rows if row.get("reason")]
    if reasons:
        lines += ["", "## Coverage notes", ""]
        lines.extend(f"- {row['workflow']} · {row['workload']}: {row['reason']}" for row in reasons)
    if "comparison" in evidence:
        lines += ["", "## Before and after", "", f"Baseline revision `{evidence['baseline_revision']}`.", "",
                  "| Workload | Scope | Baseline | Candidate | Measure | Change s | RAM change GiB | VRAM change GiB |",
                  "| --- | --- | --- | --- | --- | ---: | ---: | ---: |"]
        for row in evidence["comparison"]:
            lines.append(f"| {row['workload']} | {row['kind']} | {row['baseline']} | {row['candidate']} | "
                         f"{row['metric_name'] or '—'} | {fmt(row['delta_s'])} | {fmt(row['delta_ram_gib'])} | {fmt(row['delta_vram_gib'])} |")
        lines += ["", "Changes use matching setups and passing runs. Negative values mean less time or memory in the candidate."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for JSON, Markdown, and any raw live results")
    parser.add_argument("--baseline", type=Path, help="Earlier P05 release.json to compare against")
    parser.add_argument("--live-code", action="store_true", help="Run the three live Code workloads on local Strata")
    parser.add_argument("--context", choices=WINDOWS, default="256k")
    parser.add_argument("--fixture-timeout", type=float, default=90)
    parser.add_argument("--live-timeout", type=float, default=1200)
    args = parser.parse_args()
    if sys.version_info < (3, 11) or not all(math.isfinite(value) and value > 0 for value in (args.fixture_timeout, args.live_timeout)):
        parser.error("Use Python 3.11 or newer and positive timeouts.")
    try:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
        if baseline is not None and baseline["suite"] != SUITE:
            raise ValueError("Use a baseline from the same P05 suite version.")
        directory = args.output.resolve()
        directory.mkdir(exist_ok=False)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=local.ROOT, text=True).strip()
        results = []
        active_fixture = None
        interrupted = False
        try:
            for name in FIXTURE_SCOPE:
                active_fixture = name
                row = fixture_result(name, local.run(name, args.fixture_timeout))
                results.append(row)
                active_fixture = None
                print(f"{name}: {row['status']}", flush=True)
            model, window = loaded_model() if args.live_code else ("", 0)
            if args.live_code and model and window == WINDOWS[args.context]:
                results.extend(run_live_code(directory, args.context, model, args.live_timeout, revision))
            else:
                reason = (f"Load a Strata model at {args.context} and run with --live-code." if args.live_code else
                          "Select --live-code to run this workload.")
                results.extend(status_line(key, "unverified", reason) for key in LIVE_CODE)
        except KeyboardInterrupt:
            interrupted = True
            completed = {row["workload"] for row in results}
            for name, workflow in FIXTURE_SCOPE.items():
                if name not in completed:
                    results.append({"workload": name, "workflow": workflow, "kind": "fixture", "tests_run": 0,
                                    "status": "interrupted" if name == active_fixture else "unverified",
                                    "reason": "The release check was stopped."})
            results.extend(status_line(key, "unverified", "The release check was stopped.")
                           for key in LIVE_CODE if key not in completed)
        results.extend({"workload": workflow, "workflow": workflow, "kind": "live", "status": "unverified", "reason": reason}
                       for workflow, reason in MANUAL_LIVE.items())
        evidence = {"suite": SUITE, "revision": revision, "created": datetime.now(timezone.utc).isoformat(),
                    "runtime": {"platform": platform.platform(), "python": platform.python_version()}, "results": results}
        if baseline is not None:
            evidence.update(baseline_revision=baseline["revision"], comparison=compare_reports(baseline, evidence))
        (directory / "release.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        (directory / "release.md").write_text(markdown(evidence), encoding="utf-8")
        print(f"Release evidence: {directory}")
        if interrupted:
            return 130
        return int(any(row["status"] in FAILURES or (args.live_code and row["workload"] in LIVE_CODE and row["status"] != "passed")
                       for row in results))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"Release check error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
