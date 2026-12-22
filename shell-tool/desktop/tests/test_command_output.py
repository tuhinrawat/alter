"""Exercise E02 without a model, and through PowerShell on Windows."""

import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)

from command_output import Transcript, diagnostics, result_text


ERROR_LINES = [r"src\main.ts(14,7): error TS2322: Type 'string' is not assignable to type 'number'.",
               "    Expected a numeric total.", "    ~~~~~"]
NOISE = "building " + "x" * 85


class CommandOutput(unittest.TestCase):
    def setUp(self):
        self.transcript = Transcript(threading.RLock())
        self.addCleanup(self.transcript.clear)
        self.entry = self.transcript.add(id="build", kind="run")

    def test_retains_the_multiline_failure_between_large_head_and_tail(self):
        text = "\n".join([NOISE] * 400 + ERROR_LINES + [NOISE] * 800)
        for line in text.split("\n"):
            self.transcript.append(self.entry, line + "\n")
        self.assertNotIn(ERROR_LINES[0], self.entry["output"])
        outcome = self.transcript.complete(self.entry, text, 7, 0, False, 1, "project", "session")
        self.assertTrue(outcome["failed"])
        self.assertEqual(outcome["exit_code"], 7)
        self.assertEqual(outcome["paths"], [r"src\main.ts"])
        result = result_text(text, outcome, 30000, compact=True)
        self.assertLess(len(result), 6000)
        self.assertIn("exit code 7", result)
        self.assertIn("output lines 401–403", result)
        self.assertIn("\n".join(ERROR_LINES), result)
        self.assertIn('read_output(run_id="build", start_line=N)', result)
        self.assertEqual(self.transcript.read("build"), text)
        self.assertEqual(self.transcript.read("build", owner="session", start_line=401, count=3),
                         "\n".join(ERROR_LINES) + "\n")
        self.assertIsNone(self.transcript.read("build", owner="other"))

    def test_test_failures_take_precedence_over_earlier_warnings(self):
        text = "\n".join(["warning: unused import"] * 8 + ["FAILED tests/test_totals.py::test_negative - AssertionError", "FAIL: test_total (tests.TestTotals)"])
        found = diagnostics(text)
        self.assertEqual([row["level"] for row in found], ["error", "error", "warning", "warning"])
        self.assertEqual(found[0]["start_line"], 9)

    def test_powershell_errors_and_restarts_remain_distinct_from_exit_status(self):
        outcome = self.transcript.complete(self.entry, "command output", 0, 1, False, 1, "project")
        self.assertTrue(outcome["failed"])
        self.assertIn("exit code 0, 1 PowerShell error", result_text("command output", outcome, 30000))
        outcome = self.transcript.complete(self.entry, "partial output", -1, 1, True, 1, "project")
        self.assertTrue(outcome["interrupted"])
        self.assertIn("terminal restarted", result_text("partial output", outcome, 30000))
        self.assertEqual(self.transcript.read("build"), "partial output")

    def test_unavailable_storage_keeps_the_failure_and_exact_excerpt(self):
        text = "\n".join(ERROR_LINES)
        with patch("command_output.tempfile.TemporaryFile", side_effect=OSError):
            outcome = self.transcript.complete(self.entry, text, 7, 0, False, 1, "project", "session")
        self.assertIsNone(outcome["transcript_id"])
        self.assertIn(text, result_text(text, outcome, 30000, compact=True))

    def test_existing_background_log_can_supply_the_full_transcript(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "job.log")
            text = "\n".join(ERROR_LINES)
            with open(path, "w", encoding="utf-8") as log:
                log.write(text)
            output = open(path, encoding="utf-8")
            try:
                outcome = self.transcript.complete(self.entry, output.read(), 2, 0, False, 1,
                                                   "project", "session", output=output)
                self.assertEqual(outcome["exit_code"], 2)
                self.assertEqual(self.transcript.read("build"), text)
                self.assertFalse(output.closed)
            finally:
                self.transcript.clear()
            self.assertTrue(output.closed)
            self.assertTrue(os.path.isfile(path))

    def test_eviction_and_reset_remove_full_output_with_the_history(self):
        self.transcript.complete(self.entry, "output", 0, 0, False, 1, "project", "session")
        for n in range(60):
            latest = self.transcript.add(id=f"run-{n}")
        self.assertIsNone(self.transcript.read("build"))
        self.transcript.complete(latest, "other output", 0, 0, False, 1, "project")
        self.transcript.clear()
        self.assertIsNone(self.transcript.read(latest["id"]))


@unittest.skipUnless(sys.platform == "win32", "Requires Windows PowerShell")
class WindowsCommand(unittest.TestCase):
    def test_powershell_command_result_and_transcript(self):
        import terminal_host as host

        with tempfile.TemporaryDirectory() as folder, patch.object(host, "log"), patch.object(host.pages, "noticed", return_value=[]):
            transcript = Transcript(threading.RLock())
            with patch.object(host, "transcript", transcript), patch.object(host, "ask") as ask:
                session = host.Session(cwd=folder)
                try:
                    entry = transcript.add(id="build", kind="run", output="")
                    ask.return_value = "allow", entry
                    noise = "1..850 | ForEach-Object { Write-Output ('building ' + ('x' * 85)) }; "
                    problem = "Write-Output " + ",".join("'" + line.replace("'", "''") + "'" for line in ERROR_LINES) + "; "
                    exe = sys.executable.replace("'", "''")
                    command = noise + problem + noise + f"& '{exe}' -c 'raise SystemExit(7)'"
                    result, failed, outcome = host.run_tool_with_outcome({"command": command}, "call", session,
                                                                         {"session": "code"}, owner="code")
                    self.assertTrue(failed)
                    self.assertEqual(outcome["exit_code"], 7)
                    self.assertIn(ERROR_LINES[0], result)
                    self.assertNotIn(ERROR_LINES[0], entry["output"])
                    self.assertIn("\n".join(ERROR_LINES), transcript.read("build", owner="code"))
                finally:
                    host.kill_tree(session.p.pid)
                    session.p.wait(timeout=10)
                    transcript.clear()


if __name__ == "__main__":
    unittest.main()
