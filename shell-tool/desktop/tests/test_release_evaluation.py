"""Exercise the release gate with known passing, failing, and missing evidence."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "research"))
import evaluate_release as release


class ReleaseEvaluation(unittest.TestCase):
    def test_zero_executed_cases_cannot_pass(self):
        fixture = {"workload": "metrics", "fixture": "test_metrics.py", "cases": [], "status": "passed"}
        for output, tests, status in (
            ("Ran 0 tests in 0.002s\n\nOK", 0, "unverified"),
            ("Ran 1 test in 0.002s\n\nOK (skipped=1)", 0, "unverified"),
            ("Ran 2 tests in 0.002s\n\nOK (skipped=1)", 1, "passed"),
        ):
            result = release.fixture_result("metrics", {**fixture, "output": output})
            self.assertEqual((result["tests_run"], result["status"]), (tests, status))

    def test_compaction_rejects_wrong_outcome_and_different_context(self):
        report = {"model": "fixture", "context": 262144, "case": release.COMPACTION_CASE, "start": "warm",
                  "variant": "optimized", "fast_mode": False, "verified": True, "policy_checks": {"route": True},
                  "evidence": {"exact_old_diagnostic": False}, "metrics": {"resume_s": 31}}
        self.assertFalse(release.code_evidence("compaction", report, "fixture", 262144)["verified"])
        report["evidence"]["exact_old_diagnostic"] = True
        self.assertTrue(release.code_evidence("compaction", report, "fixture", 262144)["verified"])
        with self.assertRaisesRegex(ValueError, "different model or context"):
            release.code_evidence("compaction", report, "fixture", 65536)

    def test_scheduling_requires_two_complete_pairs_and_verified_results(self):
        trials = [{"pair": pair, "mode": mode, "verified": True, "checks": {"foreground_completed": True},
                   "foreground_first_output_s": pair} for pair in (1, 2) for mode in ("priority", "memory-guard")]
        report = {"model": "fixture", "window": 262144, "simulated_memory_pressure": True, "trials": trials}
        result = release.code_evidence("memory_guard", report, "fixture", 262144)
        self.assertTrue(result["verified"])
        self.assertEqual(result["measurement"], 1.5)
        trials[0]["checks"]["foreground_completed"] = False
        self.assertFalse(release.code_evidence("memory_guard", report, "fixture", 262144)["verified"])
        trials.pop()
        with self.assertRaisesRegex(ValueError, "both variants in both pairs"):
            release.code_evidence("memory_guard", report, "fixture", 262144)

    def test_deltas_require_matched_passes(self):
        row = {"kind": "live", "workload": "compaction", "status": "passed", "config": {"window": 262144},
               "measurement": 30, "measurements": {"peak_ram_bytes": 48 * 2**30}}
        report = {"suite": release.SUITE, "runtime": {"platform": "Windows", "python": "3.12.0"}, "results": [row]}
        candidate = {**row, "measurement": 25, "measurements": {"peak_ram_bytes": 49 * 2**30}}
        change = release.compare_reports(report, {**report, "results": [candidate]})[0]
        self.assertEqual((change["delta_s"], change["delta_ram_gib"], change["delta_vram_gib"]), (-5, 1, None))
        for overrides in ({"status": "failed"}, {"status": "interrupted"}, {"status": "unverified"}, {"config": {"window": 65536}}):
            change = release.compare_reports(report, {**report, "results": [{**candidate, **overrides}]})[0]
            self.assertIsNone(change["delta_s"])
            self.assertIsNone(change["delta_ram_gib"])
        with self.assertRaisesRegex(ValueError, "same suite version"):
            release.compare_reports(report, {**report, "suite": "other"})

    def test_live_missing_report_keeps_status_and_output(self):
        proc = subprocess.CompletedProcess([], 2, stdout="", stderr="No loaded context")
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()), \
                patch.object(release, "loaded_model", return_value=("fixture", 262144)), \
                patch.object(release.subprocess, "run", return_value=proc):
            rows = list(release.run_live_code(Path(directory), "256k", "fixture", 60, "revision"))
        self.assertEqual([row["workload"] for row in rows], list(release.LIVE_CODE))
        self.assertTrue(all(row["status"] == "unverified" and row["output"] == "No loaded context" for row in rows))

    def test_interrupted_fixture_retains_completed_results(self):
        fixture = {"workload": "metrics", "fixture": "test_metrics.py", "cases": [], "status": "passed",
                   "output": "Ran 1 test in 0.001s\n\nOK"}
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            output = Path(directory) / "run"
            with patch.object(sys, "argv", ["evaluate_release.py", "--output", str(output)]), \
                    patch.object(release.subprocess, "check_output", return_value="revision"), \
                    patch.object(release.platform, "platform", return_value="Windows fixture"), \
                    patch.object(release.local, "run", side_effect=[fixture, KeyboardInterrupt]):
                self.assertEqual(release.main(), 130)
            rows = json.loads((output / "release.json").read_text(encoding="utf-8"))["results"]
            self.assertTrue((output / "release.md").is_file())
        self.assertEqual([row["status"] for row in rows[:3]], ["passed", "interrupted", "unverified"])


if __name__ == "__main__":
    unittest.main()
