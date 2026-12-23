"""E05 receipts for an actual failing and passing fixture, approvals and review evidence."""

from contextlib import nullcontext
import json
from pathlib import Path
import os
from queue import Queue
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from threading import Lock
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "shell-tool"), str(ROOT / "research")]
from test_managed_jobs import host
from prepare_verification_ui import TASKS
import verification


class Verification(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = folder / "Orders"
        self.root.mkdir()
        for name, text in TASKS["A"].items():
            (self.root / name).write_text(text, encoding="utf-8")
        self.agent = host.agent
        self.session = self.agent.Session(str(self.root))
        self.enterContext(patch.multiple(host, transcript=host.Transcript(host.lock), log=lambda message: None))
        self.enterContext(patch.multiple(self.agent, H=host, DATA=str(folder / "history"), sessions={self.session.id: self.session}))
        self.enterContext(patch.object(host.pages, "noticed", return_value=[]))
        self.addCleanup(host.transcript.clear)
        if sys.platform == "win32":
            self.shell = host.Session(cwd=str(self.root))
            self.addCleanup(self.close_shell)
        else:
            self.shell = SimpleNamespace(cwd=str(self.root), run=self.portable_run)
        self.enterContext(patch.object(self.agent, "terminal", return_value=self.shell))

    def close_shell(self):
        if self.shell.p.poll() is None:
            host.kill_tree(self.shell.p.pid)
            self.shell.p.wait(timeout=8)

    def portable_run(self, command, timeout, entry, *, cwd=None, test_scope=None, **_):
        root = cwd or self.shell.cwd
        project = os.path.normcase(os.path.realpath(root))
        paths = test_scope[1] if test_scope and test_scope[0] == project else ()
        if paths:
            host.transcript.update(entry, test_files_start=verification.file_versions(root, paths))
        completed = subprocess.run([sys.executable, *shlex.split(command)[1:]], cwd=root, timeout=timeout,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        host.transcript.update(entry, start_cwd=project)
        if paths:
            host.transcript.update(entry, test_files_end=verification.file_versions(root, paths))
        host.transcript.append(entry, completed.stdout)
        return completed.stdout, completed.returncode, 0, False, root

    def check(self, *, decision="allow", direct=False, command="python -B -m unittest -v"):
        s = self.session
        terminal_row = host.transcript.add(id=f"terminal-{len(s.entries)}", status="waiting")
        args = {"command": command, "background": False}
        row = s.add(kind="tool", name="run_command", args=args, status="running", project_command=direct)
        with patch.object(host, "ask", return_value=(decision, terminal_row)):
            if direct:
                from threading import Event
                self.agent.run_project_command(s, str(self.root), args, "Python tests", row, Event())
            else:
                result, ok = self.agent.do_tool(s, "run_command", args, None, row)
                s.upd(row, status="done" if ok else "error", result=str(result))
        return row

    def edit(self, expression):
        path = self.root / "orders.py"
        old = path.read_text(encoding="utf-8")
        new = old[:old.index("    return")] + f"    return {expression}\n"
        return self.agent.record_change(self.session, self.agent.T.prepare_write(str(self.root), path.name, new))

    def summary(self):
        s = self.session
        self.agent.record_verification(s, s.entries, s.changes)
        return s.entries[-1]

    def test_actual_failure_and_passing_rerun_are_kept_separate(self):
        agent = self.agent
        command = {"command": "python -B -m unittest -v"}
        planned = [("run_command", command), ("read_file", {"path": "orders.py"}),
                   ("edit_file", {"path": "orders.py", "old_text": "shortage // case_size",
                                  "new_text": "-(-shortage // case_size)"}), ("run_command", command)]
        turns = [("", [{"id": str(i), "name": name, "args": json.dumps(args)}], "tool_calls")
                 for i, (name, args) in enumerate(planned, 1)] + [("The repair is complete.", [], "stop")]
        budget = {"input": 0, "summary_at": 100, "over_limit": False}
        want = {"must": [("M1", "A partial case rounds up.")], "must_not": [], "rejects": []}

        def approve(command, description, background, call_id, sess, extra):
            row = host.transcript.add(id=f"terminal-{call_id}", status="running") if extra["kind"] == "command" else None
            return "allow", row

        with patch.object(host, "ask", side_effect=approve), patch.multiple(
            agent, model_info=lambda: ("fixture", 32768), prepare_code_request=lambda *a: ({}, budget),
            stream=lambda *_a, **_kw: turns.pop(0), check_ready=lambda _: False,
            plan_wanted=lambda *_: (False, ""), lessons_fired=lambda _: None,
            decide_log=lambda *_: None, maybe_rescue=lambda *_: None, maybe_critic=lambda *_: None,
            record_run=lambda *_: None
        ), patch.object(agent.code_lane, "check_scope", return_value=nullcontext()), patch.object(agent.F, "ledger", return_value=[]), \
            patch.object(agent.askcheck, "needs", return_value=want), patch.object(agent.askcheck, "review_checks",
                side_effect=lambda _text, ids, _effort, **_kw: [{"id": i, "state": "met"} for i in ids]):
            agent.run(self.session, "Fix partial cases in orders.py and run the project tests before and after the edit.")
        self.assertFalse(turns)
        self.assertFalse([e for e in self.session.entries if e["kind"] == "error"])
        report = self.session.entries[-1]
        self.assertEqual(report["kind"], "verification")
        self.assertEqual(report["review"]["status"], "reviewed")
        old, new = report["tests"]
        self.assertEqual((old["status"], old["phase"], old["exit"]), ("failed", "Before the last edit", 1))
        self.assertIn("test_partial_case_rounds_up", old["detail"])
        self.assertEqual((new["status"], new["phase"], new["count"], new["exit"]), ("passed", "After the last edit", 3, 0))
        self.assertIsNotNone(new["transcript"])
        self.assertTrue(new["tracked"])
        self.assertEqual(report["files"], [{"path": "orders.py", "checks": [
            {"name": "Python syntax", "status": "passed", "detail": ""}]}])
        self.session.save()
        restored = self.agent.Session.load(str(self.root), self.session.id)
        self.assertEqual(restored.entries[-1], report)

    def test_changed_files_and_approved_rerun(self):
        s = self.session
        request = s.add(kind="user", text="Fix orders and run the tests.")
        s.active_request = request["id"]
        self.edit("-(-shortage // case_size)")
        original = self.check()
        self.summary()
        s.active_request = None
        s.context_budget = {}
        s.save()
        s = self.agent.sessions[s.id] = self.agent.Session.load(s.root, s.id)
        query = {"id": [s.id], "since": [str(s.rev)], "instance": [s.instance]}

        def check_files():
            result = self.agent.handle("GET", "/agent/session", query, {})[1]
            return result["test_files"]

        self.assertEqual(check_files(), {"id": original["id"], "paths": ["orders.py"],
                                         "changed": [], "during": [], "unavailable": []})
        file = self.root / "orders.py"
        old = file.read_bytes()
        stat = file.stat()
        file.write_bytes(old.replace(b"//", b" /", 1))
        os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(check_files()["changed"], ["orders.py"])

        self.agent.remember(s.root)
        project_query = {"project": [s.root]}
        other = self.agent.Session(s.root, title="Independent Code session")
        self.agent.sessions[other.id] = other
        other.save()

        def project_notice():
            status, data = self.agent.handle("GET", "/agent/project-test-notice", project_query, {})
            self.assertEqual(status, 200)
            return data["notice"]

        notice = project_notice()
        self.assertEqual((notice["session"], notice["title"], notice["card"], notice["changed"]),
                         (s.id, s.title, s.entries[-1]["id"], ["orders.py"]))
        unrelated = self.root.parent / "Other project"
        unrelated.mkdir()
        self.agent.remember(str(unrelated))
        self.assertEqual(self.agent.handle("GET", "/agent/project-test-notice", {"project": [str(unrelated)]}, {}),
                         (200, {"notice": None}))
        # A Code session that is closed in every browser can still own the result.
        self.agent.sessions.pop(s.id)
        self.assertEqual(project_notice(), notice)
        s = self.agent.get_session(s.id, s.root)
        target = {"project": s.root, "session": notice["session"], "id": "rerun", "test": notice["id"],
                  "command": "echo this submitted value is ignored", "background": True}
        for decision in ("deny", "allow"):
            with patch.object(self.agent.threading, "Thread") as worker:
                status, _ = self.agent.handle("POST", "/agent/project-commands", {}, target)
                self.assertEqual(status, 200)
                self.assertEqual(self.agent.handle("POST", "/agent/project-commands", {}, target)[0], 409)
            terminal_row = host.transcript.add(id=f"rerun-{decision}", status="waiting")

            def approve(*args):
                if decision == "allow":
                    # This change happens while the approval card is open.
                    file.write_bytes(old + b"\n# Reviewed by the operator.\n")
                return decision, terminal_row

            with patch.object(host, "ask", side_effect=approve) as asked:
                worker.call_args.kwargs["target"](*worker.call_args.kwargs["args"])
            command, _, background, _, _, details = asked.call_args.args
            self.assertEqual(command, original["args"]["command"])
            self.assertFalse(background)
            self.assertTrue(details["require_approval"])
            self.assertEqual(details["cwd"], str(self.root))
            if decision == "deny":
                self.assertEqual(s.entries[-1]["tests"][0]["status"], "not_run")
                self.assertEqual(check_files()["changed"], ["orders.py"])
                self.assertEqual(project_notice(), notice)
        self.assertEqual(s.entries[-1]["tests"][0]["status"], "passed")
        self.assertIsNone(project_notice())
        self.assertFalse(other.entries)
        self.assertNotEqual(check_files()["id"], original["id"])
        self.assertEqual(check_files()["changed"], [])
        self.assertEqual(self.agent.handle("POST", "/agent/project-commands", {}, target)[0], 409)
        file.unlink()
        self.assertEqual(check_files()["changed"], ["orders.py"])

    def test_changes_during_execution_keep_the_pass_historical(self):
        path = self.root / "orders.py"
        before = verification.file_versions(str(self.root), [path.name])
        old = path.read_bytes()
        shell = object.__new__(host.Session)
        shell.run_lock, shell.p, shell.q = Lock(), SimpleNamespace(poll=lambda: None), Queue()
        shell.cwd, shell.go_to = str(self.root), None

        def send(script):
            marker = re.search(r"__STRATA_DONE_[a-f0-9]+", script)[0]
            path.write_bytes(old + b"\n# changed during the run\n")
            shell.q.put(f"{marker} 0 0 {self.root}".encode())

        shell._send = send
        record = host.transcript.add(id="tracked-shell-command")
        args = ("python -B -m unittest -v", 1, record)
        self.assertEqual(shell.run(*args, test_scope=(os.path.normcase(str(self.root)), [path.name]))[1], 0)
        self.assertEqual(record["test_files_start"], before)
        self.assertEqual(record["test_files_end"], verification.file_versions(str(self.root), [path.name]))
        path.write_bytes(old)
        snapshot = verification.current_test_files(str(self.root), {
            "id": "test", "outcome": record,
        })
        self.assertEqual(snapshot["during"], ["orders.py"])
        self.assertEqual(snapshot["changed"], [])

    def test_deliberate_bad_edit_and_denied_direct_rerun(self):
        self.edit("0")
        failed = self.check(direct=True)
        report = self.session.entries[-1]
        self.assertEqual(failed["outcome"]["exit_code"], 1)
        self.assertEqual(report["tests"][0]["status"], "failed")
        self.check(direct=True, decision="deny")
        denied = self.session.entries[-1]["tests"][0]
        self.assertEqual(denied["status"], "not_run")
        self.assertIn("declined", denied["detail"])
        self.assertNotIn("exit", denied)
        self.assertNotIn("transcript", denied)

    def test_decline_blocks_a_repeat_only_in_the_same_code_session(self):
        command = "python -B -m unittest -v"
        seen = []

        def decline_on_card(message):
            if message.startswith("asked "):
                card = host.pending[message.split()[1]]
                seen.append(card["session"])
                card["decision"] = "deny"
                card["event"].set()

        with patch.multiple(host, pending={}, denied={}, by_call={}, log=decline_on_card), \
                patch.object(host.jobplan, "covers", return_value=False), \
                patch.object(host.autoapprove, "on", return_value=False):
            def ask(session, force=False):
                return host.ask(command, "Verification tests", False, None, self.shell,
                                {"session": session, "kind": "command", "require_approval": force})[0]

            self.assertEqual(ask("first-session"), "deny")
            self.assertEqual(ask("first-session"), "repeat")
            self.assertEqual(ask("independent-session"), "deny")
            self.assertEqual(ask("first-session", force=True), "deny")
        self.assertEqual(seen, ["first-session", "independent-session", "first-session"])

    def test_review_distinguishes_a_failed_test_run_from_a_command_that_never_ran(self):
        self.edit("0")
        failed = self.check()
        self.assertEqual(failed["outcome"]["exit_code"], 1)
        requirement = ("M1", "The test suite is run exactly once using python -B -m unittest -v.")
        want = {"must": [requirement], "must_not": [], "rejects": []}
        check = self.agent.askcheck
        payloads = []

        def false_finding(text, ids, effort, **_):
            payloads.append(text)
            return [{"id": ident, "state": "not met", "why": "The command errored so it did not run."}
                    if ident == "M1" else {"id": ident, "state": "met"} for ident in ids]

        with patch.object(self.agent.code_lane, "check_scope", return_value=nullcontext()), \
                patch.object(check, "needs", return_value=want), patch.object(check, "review_checks", side_effect=false_finding):
            report = {}
            self.assertFalse(self.agent.against_request(self.session,
                "Run python -B -m unittest -v exactly once and report the failing tests.", 0, 0, 0, report=report))
        self.assertIn("command executed, exit code 1; test runner reported 3 tests", payloads[0])
        self.assertEqual(report["status"], "reviewed")
        self.assertEqual(report["requirements"], [{"text": requirement[1], "status": "confirmed"}])

        project = os.path.normcase(str(self.root))
        denied = self.check(decision="deny")
        self.assertIn("command did not run", verification.review_steps([denied]))
        self.assertEqual(verification.confirmed_test_runs([requirement], [denied], project), set())
        self.assertEqual(verification.confirmed_test_runs([requirement], [failed, failed], project), set())
        self.assertEqual(verification.confirmed_test_runs([("M2", "The project tests pass.")], [failed], project), set())
        self.assertEqual(verification.confirmed_test_runs([requirement], [failed], str(self.root.parent)), set())

    def test_zero_tests_unknown_start_and_interruption_are_never_passes(self):
        self.check(command="python -B -m unittest discover -p does_not_exist.py")
        self.assertEqual(self.summary()["tests"][0]["status"], "not_run")
        entry = self.session.entries[0]
        outcome = entry["outcome"]
        outcome.update(exit_code=0, failed=False, test_count=3, start_cwd=str(self.root.parent))
        self.assertEqual(self.summary()["tests"][0]["status"], "incomplete")
        outcome.update(start_cwd=os.path.normcase(str(self.root)), interrupted=True)
        self.assertEqual(self.summary()["tests"][0]["status"], "incomplete")
        self.assertIsNone(verification.test_runner("echo pytest"))
        self.assertIsNone(verification.test_runner("python -m unittest; exit 0"))
        self.assertIsNotNone(verification.test_runner("npm.cmd run test"))

    def test_review_receipt_requires_complete_verdict(self):
        check = self.agent.askcheck
        want = {"must": [("M1", "A partial case rounds up.")], "must_not": [], "rejects": []}
        review = {}
        with patch.object(check, "review_checks", return_value=[{"id": "M1", "state": "met"}]):
            self.assertEqual(check.look("Round up partial cases.", "Done.", {}, want, report=review), [])
            self.assertFalse(review["complete"])
            self.assertEqual(review["requirements"][0]["status"], "unconfirmed")
        with patch.object(check, "review_checks", side_effect=lambda text, ids, effort, **_: [
            {"id": ident, "state": "met"} for ident in ids
        ]):
            self.assertEqual(check.look("Round up partial cases.", "Done.", {}, want, report=review), [])
            self.assertTrue(review["complete"])
            self.assertEqual(review["requirements"][0]["status"], "met")


if __name__ == "__main__":
    unittest.main()
