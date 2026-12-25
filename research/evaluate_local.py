"""Run Alter's existing regression fixtures and record their outcomes as JSON.

Use the same Python and selections on the baseline and candidate. Fixture
results describe correctness and suite runtime, not live model performance.
"""

import argparse
import json
import platform
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "shell-tool" / "desktop" / "tests"
WINDOWS = sys.platform == "win32"
FIXTURES = {
    "metrics": ("test_metrics.py", () if WINDOWS else ("Recording", "Problems")),
    "coding": ("test_editcheck.py", () if WINDOWS else (
        "Checks.test_python",
        "Checks.test_javascript",
        "Checks.test_other_files_get_no_check",
        "Checks.test_tests_are_named_with_their_command_not_run",
        "Checks.test_a_check_never_breaks_the_edit",
    )),
    "project_search": ("test_codemap.py", ()),
    "project_file_search": ("test_project_file_search.py", ()),
    "project_commands": ("test_project_commands.py", ()),
    "git_review": ("test_git_review.py", ()),
    "managed_jobs": ("test_managed_jobs.py", ()),
    "staged_verification": ("test_staged_verification.py", ()),
    "pc_file_search": ("test_files.py", ("Files.test_find",)),
    "terminal_results": ("test_command_output.py", ()),
    "tool_observations": ("test_tool_observations.py", ()),
    "prompt_prefix": ("test_prompt_prefix.py", ()),
    "context_budget": ("test_context_budget.py", ()),
    "long_session_benchmark": ("test_long_session_benchmark.py", ()),
    "code_scheduling": ("test_code_scheduling.py", ()),
    "session_recovery": ("test_session_store.py", ()),
    "request_recovery": ("test_request_recovery.py", ()),
    "research_checks": ("test_askcheck.py", ("Claims",)),
    "research_sources": ("test_gather.py", ("Gather.test_the_facts_come_back_in_a_table_and_as_proof",
                                           "Gather.test_a_value_that_is_not_on_the_page_never_counts",
                                           "Gather.test_many_pages_keep_their_own_facts")),
    "design_preview": ("test_pages.py", () if WINDOWS else (
        "PagesTest.test_make_show_and_change",
        "PagesTest.test_browser_review_is_scoped_to_new_chat_mockups",
        "PagesTest.test_a_page_from_a_private_chat_gets_nothing_from_the_web",
        "PagesTest.test_bad_calls",
        "PagesTest.test_only_this_page_and_its_parts_are_served",
        "PagesTest.test_phone_is_recognised",
    )),
    "browser_sources": ("test_gather.py", ()),
    "deployment": ("test_deployment.py", ()),
    "switcher": ("test_switcher.py", ()),
    "browser": ("test_web.py", ()),
    "windows_apps": ("test_computer.py", ()),
    "frontier_handoff": ("test_frontier_handoff.py", ()),
    "release_evaluation": ("test_release_evaluation.py", ()),
}
WINDOWS_ONLY = {"pc_file_search", "research_checks", "research_sources", "browser", "windows_apps"}
LIVE_WORKLOADS = {
    "coding_and_frontier": "research/frontier-eval/run_ab.py",
    "long_session": "research/benchmark_long_session.py",
    "code_scheduling": "research/benchmark_code_scheduling.py",
    "browser": "shell-tool/desktop/tests/eval_web.py",
    "windows_apps": "shell-tool/desktop/tests/eval_qwen.py",
    "research": "shell-tool/desktop/tests/eval_search_hard.py",
    "design_quality": None,
}


def run(name, timeout):
    script, cases = FIXTURES[name]
    result = {"workload": name, "fixture": script, "cases": list(cases)}
    if name in WINDOWS_ONLY and not WINDOWS:
        return {**result, "status": "unverified", "reason": "Windows runtime required"}
    began = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-I", "-B", str(TESTS / script), *cases],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {**result, "status": "timeout", "seconds": round(time.perf_counter() - began, 3)}
    return {**result, "status": "passed" if proc.returncode == 0 else "failed",
            "seconds": round(time.perf_counter() - began, 3), "exit_code": proc.returncode,
            "output": (proc.stdout + proc.stderr)[-6000:]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", choices=FIXTURES, help="Select a workload; repeat to select more")
    parser.add_argument("--timeout", type=float, default=90, help="Limit for each fixture in seconds")
    parser.add_argument("--output", type=Path, help="Write JSON evidence to this file")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("use Python 3.11 or newer for Alter's regression fixtures")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    results = [run(name, args.timeout) for name in dict.fromkeys(args.only or FIXTURES)]
    evidence = {"platform": platform.platform(), "python": platform.python_version(), "fixtures": results,
                "live": [{"workload": name, "status": "unverified", "entry_point": script}
                         for name, script in LIVE_WORKLOADS.items()]}
    if args.output:
        args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    for result in results:
        print(f"{result['workload']}: {result['status']}", flush=True)
        if result["status"] == "failed":
            print(result["output"], file=sys.stderr)
    print("Live workload quality and latency were not measured by these fixtures.")
    return int(any(x["status"] in {"failed", "timeout"} for x in results))


if __name__ == "__main__":
    raise SystemExit(main())
