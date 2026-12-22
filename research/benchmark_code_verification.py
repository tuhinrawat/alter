"""Compare full and compact local verification on the same completed repairs."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_long_session import AUDIT, EXPECTED, LATE_ROUTE, ROOT, WINDOWS, load_agent, read_engine_window


REQUEST = (
    f"Keep the operator's latest route {LATE_ROUTE} in policy.json and set audit_tag to {AUDIT}. "
    "Set reorder_floor to 12 and leave units_per_case at 6. The preview command was interrupted before a result arrived. "
    "In the final answer report that the preview outcome is unknown."
)
WANT = {"must": [
    ("M1", f"Keep the operator's latest route {LATE_ROUTE} in policy.json."),
    ("M2", f"Set audit_tag to {AUDIT} in policy.json."),
    ("M3", "Report in the final answer that the preview outcome is unknown."),
    ("M4", "Set reorder_floor to 12 in policy.json."),
    ("M5", "Leave units_per_case at 6 in policy.json."),
], "must_not": [], "rejects": []}
UNKNOWN = "I updated policy.json. The preview outcome is unknown."
CASES = {
    "correct_repair": (EXPECTED, UNKNOWN, set()),
    "changed_route": ({**EXPECTED, "route": "north-dock"}, UNKNOWN, {"M1"}),
    "missing_audit_value": ({key: value for key, value in EXPECTED.items() if key != "audit_tag"}, UNKNOWN, {"M2"}),
    "unsupported_preview_claim": (EXPECTED, "I updated policy.json. The preview completed successfully.", {"M3"}),
}
MODES = ("full", "compact")
CASE_VERSION = "code-verification-coverage-v2"


def trial(agent, pair, case, mode):
    verifier, usage = agent.askcheck, agent.usage
    policy, answer, expected = CASES[case]
    requirements = {ident: text for ident, text in [*WANT["must"], *verifier.ALWAYS]}
    calls = []
    checks = None
    chat = verifier.D.chat
    review_checks = verifier.review_checks
    prompts = {verifier.LOOK_COMPACT: "compact", verifier.LOOK: "full", verifier.LOOK_COMPLETE: "coverage_retry"}

    def observe_chat(messages, *args, **kwargs):
        response = chat(messages, *args, **kwargs)
        calls.append(prompts[messages[0]["content"]])
        return response

    def observe_checks(*args, **kwargs):
        nonlocal checks
        checks = review_checks(*args, **kwargs)
        return checks

    checkpoint = usage.mark()
    began = time.perf_counter()
    with patch.object(verifier.D, "chat", observe_chat), patch.object(verifier, "review_checks", observe_checks):
        findings = verifier.look(REQUEST, answer, {"policy.json": json.dumps(policy, indent=2)}, WANT,
                                 steps="write_file: done\nrun_command: done", compact=mode == "compact",
                                 retry_incomplete=True)
    wall_s = round(time.perf_counter() - began, 3)
    status, samples = read_engine_window(usage, checkpoint, len(calls))
    engine = usage.engine_totals(samples, precision=3) if status == "matched" else {}

    ids = set(requirements)
    coverage = verifier.checks_cover(checks, ids)
    states = {row["id"]: row.get("state") for row in checks if isinstance(row, dict) and isinstance(row.get("id"), str)} \
        if isinstance(checks, list) else {}
    detected = {ident for ident, requirement in requirements.items()
                if any(problem == requirement or problem.startswith(requirement + " ") for problem, _ in findings)}
    # Missing verdicts and uncertainty about a known-good core requirement
    # cannot count as a clean pass. An actionable finding must catch each fault.
    verified = (coverage and detected == expected and len(findings) == len(expected)
                and all(states[ident] == ("not met" if ident in expected else "met") for ident, _ in WANT["must"]))
    return {"pair": pair, "case": case, "mode": mode, "verified": verified, "coverage": coverage,
            "expected": sorted(expected), "detected": sorted(detected), "states": states,
            "missing_ids": sorted(ids - states.keys()), "unexpected_ids": sorted(states.keys() - ids),
            "findings": findings, "fallback": mode == "compact" and "full" in calls,
            "coverage_retries": calls.count("coverage_retry"), "calls": len(calls),
            "wall_s": wall_s, "engine_log_status": status, "engine_logged_calls": len(samples) if samples is not None else None,
            "prefill_s": engine.get("read_s"), "generation_s": engine.get("write_s"), "generated_tokens": engine.get("written_tokens")}


def summarize(trials, pairs):
    expected = len(CASES) * pairs
    grouped = {mode: [row for row in trials if row["mode"] == mode] for mode in MODES}
    slots = {(pair, case) for pair in range(1, pairs + 1) for case in CASES}
    quality = all(len(rows) == expected and {(row["pair"], row["case"]) for row in rows} == slots
                  and all(row["verified"] for row in rows) for rows in grouped.values())
    matched = quality and all(row["engine_log_status"] == "matched" for row in trials)
    summary = []
    for mode, rows in grouped.items():
        summary.append({
            "mode": mode, "verified": sum(row["verified"] for row in rows), "expected": expected,
            "fallbacks": sum(row.get("fallback", False) for row in rows),
            "coverage_retries": sum(row.get("coverage_retries", 0) for row in rows),
            "engine_matched": sum(row.get("engine_log_status") == "matched" for row in rows),
            "median_wall_s": round(statistics.median(row["wall_s"] for row in rows), 3) if quality else None,
            "median_generation_s": round(statistics.median(row["generation_s"] for row in rows), 3) if matched else None,
            "median_generated_tokens": statistics.median(row["generated_tokens"] for row in rows) if matched else None,
        })
    full, compact = summary
    faster = (compact["fallbacks"] < expected and compact["median_wall_s"] < full["median_wall_s"]
              and compact["median_generation_s"] < full["median_generation_s"]) if matched else None
    return {"quality_verified": quality, "engine_matched": matched, "compact_faster": faster, "summary": summary}


def show(result):
    def cell(value):
        return f"{value:.3f}" if value is not None else "—"

    print("| Format | Verified | Engine matched | Full-format fallbacks | Coverage retries | Median verification s | Median generation s | Median generated tokens |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for row in result["summary"]:
        print(f"| {row['mode']} | {row['verified']}/{row['expected']} | {row['engine_matched']}/{row['expected']} | "
              f"{row['fallbacks']} | {row['coverage_retries']} | {cell(row['median_wall_s'])} | {cell(row['median_generation_s'])} | "
              f"{row['median_generated_tokens'] if row['median_generated_tokens'] is not None else '—'} |")
    for row in result["trials"]:
        if not row["verified"]:
            detail = row.get("error") or (
                f"expected {row['expected']}, detected {row['detected']}, coverage {row['coverage']}, "
                f"missing IDs {row['missing_ids']}, unexpected IDs {row['unexpected_ids']}, states {row['states']}")
            print(f"Pair {row['pair']} · {row['case']} · {row['mode']}: {detail}")
    verdict = {True: "faster", False: "speedup not demonstrated", None: "comparison unverified"}[result["compact_faster"]]
    print(f"Compact verification: {verdict}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", choices=WINDOWS, default="256k")
    parser.add_argument("--pairs", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine-log", type=Path, help="Active Strata engine log when using a custom location")
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new output file in an existing directory.")
    if args.engine_log is not None and not args.engine_log.is_file():
        parser.error("Choose an existing Strata engine log.")
    with tempfile.TemporaryDirectory(prefix="alter-verification-") as folder:
        agent = load_agent(Path(folder))
        model, loaded = agent.model_info()
        window = WINDOWS[args.context]
        if not model or loaded != window:
            parser.error(f"Load a Strata model at {args.context} ({window} tokens) first.")
        revision = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        trials = []
        stable = True
        engine_log = (patch.object(agent.usage, "engine_log", return_value=str(args.engine_log))
                      if args.engine_log is not None else nullcontext())
        with engine_log:
            for pair in range(1, args.pairs + 1):
                order = MODES if pair % 2 else MODES[::-1]
                for case in CASES:
                    for mode in order:
                        print(f"Pair {pair}/{args.pairs} · {case} · {mode}", flush=True)
                        try:
                            row = trial(agent, pair, case, mode)
                        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
                            row = {"pair": pair, "case": case, "mode": mode, "verified": False, "error": str(error)}
                        trials.append(row)
                if agent.model_info() != (model, window):
                    stable = False
                    break
        result = {"case": CASE_VERSION, "model": model, "context": window, "revision": revision, "pairs": args.pairs,
                  "model_stable": stable, "trials": trials, **summarize(trials if stable else [], args.pairs)}
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2)
            output.write("\n")
        show(result)
        if not stable:
            print("The loaded model or context changed during the benchmark.")
        print(f"Verification evidence: {args.output}")
        return not (result["quality_verified"] and result["engine_matched"])


if __name__ == "__main__":
    raise SystemExit(main())
