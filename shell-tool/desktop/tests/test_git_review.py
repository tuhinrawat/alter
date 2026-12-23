"""Review and commit selected working files through the real Code Git routes."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
from benchmark_long_session import load_agent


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

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def write(self, path, value):
        (self.root / path).write_text(value + "\n", encoding="utf-8")

    def post(self, command, **body):
        return self.agent.handle("POST", f"/agent/git/{command}", {}, {"project": str(self.root), **body})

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
