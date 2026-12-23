"""Review and commit selected working files through the real Code Git routes."""

import shutil
import shlex
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "research"), str(Path(__file__).resolve().parent)]
from benchmark_long_session import load_agent
from test_managed_jobs import host


@unittest.skipUnless(shutil.which("git"), "requires Git")
class GitReview(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = directory / "fixture project"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Alter fixture")
        self.git("config", "user.email", "alter@example.test")
        self.git("config", "commit.gpgSign", "false")
        self.git("config", "core.hooksPath", str(self.root / ".git" / "hooks"))
        self.agent = load_agent(directory)
        self.agent.H = SimpleNamespace(NO_WINDOW=0, log=lambda _: None)
        self.agent.DATA = str(directory / "sessions")
        Path(self.agent.DATA).mkdir(exist_ok=True)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def write(self, path, value):
        (self.root / path).write_text(value + "\n", encoding="utf-8")

    def post(self, command, **body):
        return self.agent.handle("POST", f"/agent/git/{command}", {}, {"project": str(self.root), **body})

    def status(self):
        status, result = self.agent.handle("GET", "/agent/git/status", {"project": [str(self.root)]}, {})
        self.assertEqual(status, 200, result)
        return result

    def pushes(self):
        return self.status()["pushes"]

    def preview(self, files):
        status, result = self.post("commit-review", files=files)
        self.assertEqual(status, 200, result)
        return result

    def commit(self, review):
        return self.post("commit", files=review["files"], review=review["review"], message="Reviewed files")

    def test_first_commit_only_contains_the_selected_literal_path(self):
        self.write("policy [1].json", "{}")
        self.write("policy 1.json", "Unrelated untracked file")
        self.write("prepared.txt", "Unrelated staged file")
        self.git("add", "prepared.txt")
        review = self.preview(["policy [1].json"])
        self.assertEqual(review["files"], ["policy [1].json"])
        self.assertIn("+{}", review["diff"])
        self.assertNotIn("prepared.txt", review["diff"])
        self.assertEqual(self.git("diff", "--cached", "--name-only").strip(), "prepared.txt")
        self.assertEqual(self.commit(review)[0], 200)
        self.assertEqual(self.git("ls-tree", "--name-only", "HEAD").strip(), "policy [1].json")
        self.assertEqual(self.git("diff", "--cached", "--name-only").strip(), "prepared.txt")
        self.assertIn('?? "policy 1.json"', self.git("status", "--short"))

    def test_reviewed_modification_and_deletion_leave_other_index_entries_exactly_as_they_were(self):
        for path in ("policy.json", "old.py", "notes.md"):
            self.write(path, "Before")
        self.git("add", "-A")
        self.git("commit", "-qm", "Baseline")
        self.write("policy.json", "After")
        (self.root / "old.py").unlink()
        self.write("notes.md", "Already staged")
        self.git("add", "notes.md")
        self.write("notes.md", "Later working edit")
        staged = self.git("show", ":notes.md")
        review = self.preview(["policy.json", "old.py"])
        self.assertEqual(self.commit(review)[0], 200)
        self.assertEqual(set(self.git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()),
                         {"policy.json", "old.py"})
        self.assertEqual(self.git("show", ":notes.md"), staged)
        self.assertEqual((self.root / "notes.md").read_text().strip(), "Later working edit")

    def test_stale_review_and_occupied_index_leave_the_repo_intact(self):
        self.write("policy.json", "Before")
        self.git("add", "policy.json")
        self.git("commit", "-qm", "Baseline")
        self.write("policy.json", "Reviewed")
        review = self.preview(["policy.json"])
        self.write("policy.json", "Changed after review")
        self.assertEqual(self.commit(review)[0], 409)
        self.assertEqual(self.git("show", "HEAD:policy.json").strip(), "Before")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        review = self.preview(["policy.json"])
        self.git("switch", "-c", "different-branch")
        self.assertEqual(self.commit(review)[0], 409)
        self.assertEqual(self.git("show", "HEAD:policy.json").strip(), "Before")
        lock = self.root / ".git" / "index.lock"
        lock.write_text("Another Git operation", encoding="ascii")
        self.assertEqual(self.commit(review)[0], 409)
        self.assertEqual(lock.read_text(), "Another Git operation")

    def test_review_surfaces_working_file_evidence_for_the_selected_paths(self):
        self.write("policy.json", "Before")
        self.git("add", "policy.json")
        self.git("commit", "-qm", "Baseline")
        self.write("policy.json", "Tested")
        version = self.agent.verification.file_versions(str(self.root), ["policy.json"])
        recorded = self.agent.Session(str(self.root), title="Policy checks")
        self.agent.sessions[recorded.id] = recorded
        test = recorded.add(kind="tool", name="run_command", status="done", args={"command": "python -B -m unittest -v"},
                            outcome={"test_files_start": version, "test_files_end": version})
        recorded.add(kind="verification", tests=[{"id": test["id"], "tracked": True}])
        self.assertEqual(self.preview(["policy.json"])["evidence"]["changed"], [])
        self.write("policy.json", "Changed")
        result = self.preview(["policy.json"])
        self.assertEqual(result["evidence"]["changed"], ["policy.json"])
        self.assertEqual(result["test"]["session"], recorded.id)

    def test_commit_tests_use_the_approved_commit_and_keep_local_files_out(self):
        self.write("test_policy.py", 'import unittest\nfrom pathlib import Path\n\nclass Policy(unittest.TestCase):\n'
                   '    def test_marker(self):\n        self.assertTrue(Path("marker.txt").is_file())')
        self.git("add", "test_policy.py")
        self.git("commit", "-qm", "Test without marker")
        missing = self.git("rev-parse", "HEAD").strip()
        self.write("marker.txt", "Included in next commit")
        self.git("add", "marker.txt")
        self.git("commit", "-qm", "Add marker")
        passing = self.git("rev-parse", "HEAD").strip()
        self.write("notes.md", "Already staged")
        self.git("add", "notes.md")
        self.write("draft.txt", "Untracked")
        project_status = self.git("status", "--porcelain")

        session = self.agent.Session(str(self.root))
        self.agent.sessions[session.id] = session
        recorded = session.add(kind="tool", name="run_command", status="done", args={"command": "python -B -m unittest -v"},
                               outcome={"start_cwd": os.path.normcase(str(self.root)), "exit_code": 0, "test_count": 1})
        self.agent.H = host
        self.enterContext(patch.multiple(host, transcript=host.Transcript(host.lock), log=lambda _: None))
        self.addCleanup(host.transcript.clear)

        if sys.platform != "win32":
            def portable_shell(cwd):
                def run(command, timeout, entry, **kwargs):
                    result = subprocess.run([sys.executable, *shlex.split(command)[1:]], cwd=cwd, timeout=timeout,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
                    host.transcript.update(entry, start_cwd=os.path.normcase(cwd))
                    return result.stdout, result.returncode, 0, False, cwd
                return SimpleNamespace(cwd=cwd, run=run, close=lambda: None)
            self.enterContext(patch.object(host, "Session", side_effect=portable_shell))

        def history():
            status, data = self.agent.handle("GET", "/agent/git/status", {"project": [str(self.root)]}, {})
            self.assertEqual(status, 200, data)
            self.assertEqual(data["test_recipe"]["id"], recorded["id"])
            return {item["hash"]: item["test"] for item in data["commits"]}

        self.assertIsNone(history()[missing])
        for commit, decision, expected in ((missing, "deny", "not_run"), (missing, "allow", "failed"), (passing, "allow", "passed")):
            request = {"project": str(self.root), "session": session.id, "id": "test-commit", "commit": commit,
                       "test": recorded["id"], "command": "ignored browser override", "background": True}
            with patch.object(self.agent.threading, "Thread") as worker:
                self.assertEqual(self.agent.handle("POST", "/agent/project-commands", {}, request)[0], 200)
                self.assertEqual(self.agent.handle("POST", "/agent/project-commands", {}, request)[0], 409)
            self.assertEqual(history()[commit]["status"], "waiting")
            entry = host.transcript.add(id=f"{commit}-{decision}", status="waiting")
            folders = []

            def approve(command, description, background, _call_id, _shell, extra):
                checkout = Path(extra["cwd"])
                folders.append(checkout)
                self.assertIn(commit, description)
                self.assertEqual(command, recorded["args"]["command"])
                self.assertTrue(extra["require_approval"])
                self.assertFalse(background)
                self.assertNotEqual(checkout, self.root)
                self.assertFalse(checkout.exists())
                return decision, entry

            with patch.object(host, "ask", side_effect=approve):
                worker.call_args.kwargs["target"](*worker.call_args.kwargs["args"])
            self.assertTrue(folders)
            self.assertFalse(folders[0].exists())
            self.assertEqual(history()[commit]["status"], expected)
            self.assertEqual(self.git("status", "--porcelain"), project_status)
            self.assertEqual(self.git("rev-parse", "HEAD").strip(), passing)
        self.assertIn("FAILED", next(e["result"] for e in session.entries if e.get("commit_test") == missing and e.get("outcome", {}).get("exit_code") == 1))
        self.assertEqual(history()[passing]["count"], 1)
        self.agent.sessions.pop(session.id)
        self.assertEqual(history()[passing]["status"], "passed")
        recovered = self.agent.get_session(session.id, session.root)
        recovered.add(kind="tool", name="test_commit", status="waiting", project_command=True, commit_test=passing,
                      args={"command": recorded["args"]["command"], "cwd": str(self.root)})
        recovered.save()
        self.agent.sessions.pop(session.id)
        self.assertEqual(history()[passing]["status"], "incomplete")

    def test_push_review_lists_commits_and_tests_and_updates_only_the_reviewed_branch(self):
        fetch_repo, push_repo = self.root.parent / "fetch.git", self.root.parent / "push remote=fixture.git"
        self.git("init", "--bare", str(fetch_repo))
        self.git("init", "--bare", str(push_repo))
        self.git("remote", "add", "origin", str(fetch_repo))
        self.git("remote", "set-url", "--push", "origin", "review-fixture:destination")
        self.git("config", f"url.{push_repo}.insteadOf", "review-fixture:destination")
        self.git("config", f"url.{fetch_repo}.insteadOf", str(push_repo))
        self.git("config", "remote.origin.mirror", "true")
        self.git("config", "push.followTags", "true")
        for number in range(2):
            self.git("commit", "--allow-empty", "-qm", f"Commit {number + 1}")
        first = self.git("rev-parse", "HEAD^").strip()
        second = self.git("rev-parse", "HEAD").strip()
        self.git("tag", "-a", "local-tag", "-m", "Should stay local")
        self.write("not committed.txt", "Retain the staged file")
        self.git("add", "not committed.txt")
        session = self.agent.Session(str(self.root))
        self.agent.sessions[session.id] = session
        self.agent.remember(str(self.root))
        session.add(kind="tool", name="test_commit", commit_test=second, project_command=True, status="done",
                    args={"command": "python -B -m unittest -v", "cwd": str(self.root)},
                    outcome={"exit_code": 0, "start_cwd": os.path.normcase(str(self.root)), "test_count": 1})

        targets, defaults = self.agent.handle("GET", "/agent/git/push-targets", {"project": [str(self.root)]}, {})
        self.assertEqual(targets, 200)
        self.assertEqual(defaults["remote"], "origin")
        status, review = self.post("push-review", remote="origin", branch="published")
        self.assertEqual(status, 200, review)
        self.assertEqual(review["tip"], "")
        self.assertEqual([item["hash"] for item in review["commits"]], [first, second])
        self.assertIsNone(review["commits"][0]["test"])
        self.assertEqual(review["commits"][1]["test"]["status"], "passed")
        self.assertEqual(self.git("--git-dir=" + str(push_repo), "for-each-ref"), "")
        self.assertEqual(self.pushes(), [])
        confirmation = {k: review[k] for k in ("remote", "branch", "tip", "token")}
        confirmed, result = self.post("push", review={**confirmation, "commits": []})
        self.assertEqual(confirmed, 200, result)
        self.assertEqual(result["status"], "pushed")
        self.assertTrue(result["history_saved"])
        self.assertEqual(self.git("--git-dir=" + str(push_repo), "for-each-ref", "--format=%(refname) %(objectname)").strip(),
                         "refs/heads/published " + second)
        self.assertEqual(self.git("--git-dir=" + str(fetch_repo), "for-each-ref"), "")
        self.assertEqual(self.git("diff", "--cached", "--name-only").strip(), "not committed.txt")
        self.assertEqual(self.post("push-review", remote="origin", branch="published")[1]["commits"], [])
        receipt, = self.pushes()
        self.assertEqual((receipt["remote"], receipt["branch"], receipt["status"]), ("origin", "published", "pushed"))
        self.assertEqual([item["hash"] for item in receipt["commits"]], [first, second])
        self.assertIsNone(receipt["commits"][0]["test"])
        self.assertEqual(receipt["commits"][1]["test"], {"status": "passed", "exit": 0, "count": 1})
        self.assertNotIn("address", receipt)
        self.agent.sessions.pop(session.id)
        self.assertEqual(self.pushes(), [receipt])
        self.assertEqual(self.post("push", review=confirmation)[1]["status"], "up_to_date")
        self.assertEqual([item["status"] for item in self.pushes()], ["up_to_date", "pushed"])

    def test_push_refuses_stale_remote_and_local_reviews(self):
        remote = self.root.parent / "publish.git"
        self.git("init", "--bare", str(remote))
        self.git("remote", "add", "origin", str(remote))
        self.agent.remember(str(self.root))
        self.git("commit", "--allow-empty", "-qm", "Baseline")
        self.git("push", str(remote), "HEAD:refs/heads/published")
        self.git("commit", "--allow-empty", "-qm", "First change")
        first = self.git("rev-parse", "HEAD").strip()
        self.git("commit", "--allow-empty", "-qm", "Second change")
        status, review = self.post("push-review", remote="origin", branch="published")
        self.assertEqual(status, 200, review)
        self.git("push", str(remote), first + ":refs/heads/published")
        status, result = self.post("push", review=review)
        self.assertEqual(status, 409, result)
        self.assertEqual(self.git("--git-dir=" + str(remote), "rev-parse", "refs/heads/published").strip(), first)
        rejected, = self.pushes()
        self.assertEqual(rejected["status"], "failed")

        status, review = self.post("push-review", remote="origin", branch="published")
        self.assertEqual(status, 200, review)
        self.assertEqual(len(review["commits"]), 1)
        self.git("switch", "-c", "another-branch")
        self.assertEqual(self.post("push", review=review)[0], 409)
        self.assertEqual(self.git("--git-dir=" + str(remote), "rev-parse", "refs/heads/published").strip(), first)
        self.assertEqual(self.pushes(), [rejected])

    def test_interrupted_push_remains_visible_with_unknown_outcome(self):
        project_dir = self.agent.pdir(str(self.root))
        child = """
import os
import sys
sys.path.insert(0, sys.argv[1])
import push_history
push_history.record(sys.argv[2], {"remote": "origin", "branch": "main"}, [], lambda: os._exit(17), print)
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(ROOT / "shell-tool"), project_dir],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 17, result.stderr)
        receipt, = self.pushes()
        self.assertEqual((receipt["status"], receipt["remote"], receipt["branch"]), ("unknown", "origin", "main"))

    def test_sync_compares_cached_upstream_until_explicit_fetch(self):
        self.assertEqual(self.status()["sync"], {"state": "unborn"})
        self.git("switch", "-C", "local")
        self.write("policy.json", "Baseline")
        self.git("add", "policy.json")
        self.git("commit", "-qm", "Baseline")
        self.assertEqual(self.status()["sync"], {"state": "untracked"})

        remote = self.root.parent / "sync remote.git"
        peer = self.root.parent / "peer"
        self.git("init", "--bare", str(remote))
        self.git("remote", "add", "fixture", str(remote))
        self.git("push", "-u", "fixture", "HEAD:published")
        self.git("clone", "--branch", "published", str(remote), str(peer))
        synced = self.status()["sync"]
        self.assertEqual((synced["ahead"], synced["behind"], synced["upstream"], synced["last_checked"]),
                         (0, 0, "fixture/published", None))
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 403)
        self.agent.remember(str(self.root))
        self.git("update-ref", "-d", "refs/remotes/fixture/published")
        self.assertEqual(self.status()["sync"]["state"], "waiting")
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 200)
        self.git("switch", "-c", "ahead", "--track", "fixture/published")
        self.git("commit", "--allow-empty", "-qm", "Ahead of remote")
        ahead = self.status()["sync"]
        self.assertEqual((ahead["ahead"], ahead["behind"]), (1, 0))
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 409)

        self.git("switch", "local")

        self.git("-C", str(peer), "-c", "user.name=Peer", "-c", "user.email=peer@example.test", "-c", "commit.gpgSign=false",
                 "commit", "--allow-empty", "-qm", "Remote change")
        self.git("-C", str(peer), "tag", "peer-tag")
        self.git("-C", str(peer), "push", "origin", "HEAD:published", "HEAD:other", "peer-tag")
        self.assertEqual(self.status()["sync"]["behind"], 0)
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 200)
        behind = self.status()["sync"]
        self.assertEqual((behind["ahead"], behind["behind"]), (0, 1))
        self.assertGreater(behind["last_checked"], 0)
        self.assertEqual(self.git("for-each-ref", "refs/tags", "refs/remotes/fixture/other"), "")

        self.git("commit", "--allow-empty", "-qm", "Local change")
        self.write("policy.json", "Staged edit")
        self.git("add", "policy.json")
        self.write("policy.json", "Unstaged edit")
        before = self.git("rev-parse", "HEAD"), self.git("status", "--porcelain"), self.git("show", ":policy.json")
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 200)
        diverged = self.status()["sync"]
        self.assertEqual((diverged["ahead"], diverged["behind"]), (1, 1))
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("status", "--porcelain"), self.git("show", ":policy.json")), before)
        self.assertEqual((self.root / "policy.json").read_text().strip(), "Unstaged edit")

        self.git("-C", str(peer), "push", "origin", ":published")
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 409)
        self.assertEqual(self.status()["sync"], diverged)
        self.git("switch", "--detach")
        self.assertEqual(self.status()["sync"], {"state": "detached"})
        self.assertEqual(self.post("fetch", target=synced["target"])[0], 409)

    def test_changes_tracks_reviews_fast_forwards_and_resolves_a_merge(self):
        self.git("switch", "-C", "main")
        self.write("policy.txt", "Baseline")
        self.git("add", "policy.txt")
        self.git("commit", "-qm", "Baseline")
        remote = self.root.parent / "workflow.git"
        peer = self.root.parent / "peer"
        self.git("init", "--bare", str(remote))
        self.git("remote", "add", "fixture", str(remote))
        self.git("push", "fixture", "HEAD:published")
        self.git("clone", "--branch", "published", str(remote), str(peer))
        self.agent.remember(str(self.root))
        link = {"local_branch": "main", "remote": "fixture", "branch": "published"}
        self.assertEqual(self.status()["sync"]["state"], "untracked")
        status, result = self.post("upstream", **link)
        self.assertEqual(status, 200, result)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "@{upstream}").strip(), "fixture/published")

        def advance_peer(text):
            (peer / "policy.txt").write_text(text + "\n", encoding="utf-8")
            self.git("-C", str(peer), "-c", "user.name=Peer", "-c", "user.email=peer@example.test", "-c", "commit.gpgSign=false",
                     "commit", "-qam", text)
            self.git("-C", str(peer), "push", "origin", "published")
            code, output = self.post("fetch", target=self.status()["sync"]["target"])
            self.assertEqual(code, 200, output)

        advance_peer("Incoming first")
        status, stale = self.post("incoming-review")
        self.assertEqual(status, 200, stale)
        self.assertEqual(stale["mode"], "fast_forward")
        self.assertEqual([row["subject"] for row in stale["commits"]], ["Incoming first"])
        self.assertIn("+Incoming first", stale["diff"])

        advance_peer("Incoming second")
        self.assertEqual(self.post("incoming-apply", token=stale["token"])[0], 409)
        status, review = self.post("incoming-review")
        self.assertEqual(status, 200, review)
        self.write("policy.txt", "Local uncommitted edits")
        self.assertEqual(self.post("incoming-apply", token=review["token"])[0], 409)
        self.assertEqual((self.root / "policy.txt").read_text().strip(), "Local uncommitted edits")
        self.git("restore", "policy.txt")
        status, result = self.post("incoming-apply", token=review["token"])
        self.assertEqual((status, result), (200, {"state": "fast_forwarded"}))
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), review["tip"])

        self.write("policy.txt", "Current branch")
        self.git("commit", "-qam", "Current branch change")
        current = self.git("rev-parse", "HEAD").strip()
        advance_peer("Incoming conflict")
        status, diverged = self.post("incoming-review")
        self.assertEqual(status, 200, diverged)
        self.assertEqual(diverged["mode"], "merge")
        for attempt in ("abort", "resolve"):
            status, result = self.post("incoming-apply", token=diverged["token"])
            self.assertEqual((status, result), (200, {"state": "merging"}))
            merge = self.status()["merge"]
            self.assertEqual(merge["conflicts"]["policy.txt"], [1, 2, 3])
            self.assertEqual(self.post("merge-action", action="finish", token=merge["token"])[0], 409)
            self.assertEqual(self.post("discard", path="policy.txt")[0], 409)
            self.assertEqual(self.git("rev-parse", "HEAD").strip(), current)
            if attempt == "abort":
                self.assertEqual(self.post("merge-action", action="abort", token=merge["token"])[0], 200)
                self.assertIsNone(self.status()["merge"])
                self.assertEqual((self.root / "policy.txt").read_text().strip(), "Current branch")
        self.assertEqual(self.post("merge-action", action="resolved", path="policy.txt", token=merge["token"])[0], 409)
        status, result = self.post("merge-action", action="incoming", path="policy.txt", token=merge["token"])
        self.assertEqual(status, 200, result)
        self.assertEqual((self.root / "policy.txt").read_text().strip(), "Incoming conflict")
        staged = self.status()["merge"]
        self.assertEqual(staged["conflicts"], {})
        self.write("policy.txt", "Edited after reviewing the staged merge")
        self.git("add", "policy.txt")
        self.assertEqual(self.post("merge-action", action="finish", token=staged["token"], finish_token=staged["finish_token"])[0], 409)
        staged = self.status()["merge"]
        status, result = self.post("merge-action", action="finish", token=staged["token"], finish_token=staged["finish_token"])
        self.assertEqual(status, 200, result)
        self.assertIsNone(self.status()["merge"])
        self.assertEqual(self.git("show", "-s", "--format=%P", "HEAD").split(), [current, diverged["tip"]])

    def test_github_draft_uses_reviewed_published_branch_and_recorded_tests(self):
        service = self.agent.git_pr
        self.git("switch", "-C", "main")
        self.git("commit", "--allow-empty", "-qm", "Baseline")
        base_hash = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-c", "feature")
        self.write("policy.txt", "New policy")
        self.git("add", "policy.txt")
        self.git("commit", "-qm", "Change the policy")
        tip = self.git("rev-parse", "HEAD").strip()
        self.git("remote", "add", "origin", "https://github.com/alter-fixture/policy.git")
        self.agent.remember(str(self.root))
        session = self.agent.Session(str(self.root))
        self.agent.sessions[session.id] = session
        self.addCleanup(self.agent.sessions.pop, session.id)
        session.add(kind="tool", name="test_commit", commit_test=tip, project_command=True, status="done",
                    args={"command": "python -B -m unittest -v", "cwd": str(self.root)},
                    outcome={"exit_code": 0, "start_cwd": os.path.normcase(str(self.root)), "test_count": 2})
        selection = {"remote": "origin", "head": "feature", "base": "main"}
        real_run = service.subprocess.run
        calls = []

        def run(args, **kwargs):
            if args[0] != "fixture-gh":
                return real_run(args, **kwargs)
            calls.append((args, kwargs["input"]))
            return subprocess.CompletedProcess(args, 0, "https://github.com/alter-fixture/policy/pull/7\n", "")

        with patch.object(service, "transport", return_value=([], "fixture-remote", {})), \
                patch.object(service, "remote_command", return_value=f"{base_hash}\trefs/heads/main\n{tip}\trefs/heads/feature\n") as refs, \
                patch.object(service.shutil, "which", return_value="fixture-gh"), patch.object(service.subprocess, "run", side_effect=run):
            status, review = self.post("pr-review", **selection)
            self.assertEqual(status, 200, review)
            self.assertIn("policy.txt", review["body"])
            self.assertIn("Passed (2 tests)", review["body"])
            self.assertEqual(calls, [])
            self.assertEqual(self.post("pr-create", **selection, token="stale", title="Test", body="test")[0], 409)
            self.assertEqual(calls, [])
            status, result = self.post("pr-create", **selection, token=review["token"], title=review["title"], body=review["body"])
            self.assertEqual(status, 200, result)
            self.assertTrue(result["url"].endswith("/pull/7"))
            self.assertEqual(len(calls), 1)
            self.assertIn("--draft", calls[0][0])
            self.assertIn("--head=feature", calls[0][0])
            self.assertEqual(calls[0][1], review["body"])
            refs.return_value = f"{base_hash}\trefs/heads/main\n{base_hash}\trefs/heads/feature\n"
            self.assertEqual(self.post("pr-review", **selection)[0], 409)

    @unittest.skipIf(sys.platform == "win32", "uses an executable shell hook")
    def test_rejected_hook_does_not_mutate_the_real_index(self):
        self.write("policy.json", "Baseline")
        self.git("add", "policy.json")
        self.git("commit", "-qm", "Baseline")
        self.write("policy.json", "Selected")
        self.write("notes.md", "Staged independently")
        self.git("add", "notes.md")
        index = self.root / ".git" / "index"
        raw_index = index.read_bytes()
        review = self.preview(["policy.json"])
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho 'fixture hook rejected the commit' >&2\nexit 1\n", encoding="ascii")
        hook.chmod(0o755)
        status, response = self.commit(review)
        self.assertEqual(status, 400)
        self.assertIn("fixture hook rejected", response["error"])
        self.assertEqual(index.read_bytes(), raw_index)
        self.assertEqual(self.git("show", "HEAD:policy.json").strip(), "Baseline")
        self.assertFalse(index.with_name("index.lock").exists())


if __name__ == "__main__":
    unittest.main()
