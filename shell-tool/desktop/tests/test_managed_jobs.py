"""Run two project previews through the approval and job APIs without a model."""

from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "shell-tool"))
if sys.platform == "win32":
    import terminal_host as host
else:
    # This fixture exercises the host's real HTTP and job handlers. Neither
    # Windows desktop integrations and credentials are outside these routes.
    with patch.dict(sys.modules, {name: ModuleType(name) for name in ("computer", "frontier_keys", "pc_settings", "reports")}):
        import terminal_host as host
from managed_jobs import JobOutput, job_rows


SERVER = """from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

with ThreadingHTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler) as server:
    print(f"Serving http://127.0.0.1:{server.server_port}/")
    print("ALTER_ARTIFACT: index.html")
    for _ in range(270):
        print("x" * 1000)
    print(Path.cwd().name + " READY")
    server.serve_forever()
"""


class ReportedOutput(unittest.TestCase):
    def test_preview_parsing_and_artifacts_stay_in_the_run_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            worktree = root / "worktree"
            worktree.mkdir()
            (root / "outside").touch()
            (worktree / "build output").mkdir()
            result = JobOutput(str(worktree), str(root))
            result.feed("Serving http://0.0.0.")
            result.feed("0:5173/\nhttp://localhost:5173.example\nhttp://localhost:5173@example.com\n"
                        "https://example.com:9000\nhttp://localhost:99999\nhttp://localhost:0\n"
                        "ALTER_ARTIFACT: ../outside\nALTER_ARTIFACT: missing\nALTER_ARTIFACT: build output\n")
            self.assertEqual(result.previews, {"http://127.0.0.1:5173/": 5173})
            self.assertEqual(result.artifacts, [str(worktree / "build output")])

    def test_two_live_claims_for_one_port_are_flagged(self):
        rows = []
        for jd, address in (("one", "http://localhost:5173"), ("two", "http://127.0.0.1:5173/")):
            output = JobOutput(".")
            output.feed(address, final=True)
            rows.append({"id": jd, "proc": SimpleNamespace(poll=lambda: None), "command": "serve", "cwd": ".",
                         "branch": None, "started": 0, "reported": output})
        self.assertTrue(all(row["previews"][0]["conflict"] for row in job_rows(rows)))
        rows[0]["proc"] = SimpleNamespace(poll=lambda: 0)
        live, finished = job_rows(rows)
        self.assertFalse(live["previews"][0]["conflict"])
        self.assertEqual(finished["previews"], [])


class WindowsAndPortablePreviewLifecycle(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        patches = {key: {} for key in ("jobs", "pending", "denied", "by_call")}
        self.enterContext(patch.multiple(host, **patches, JOBS_DIR=str(self.root / "logs"),
                                         transcript=host.Transcript(host.lock), log=Mock()))
        self.enterContext(patch.multiple(host.agent, H=host, DATA=str(self.root / "data"), sessions={}))
        self.enterContext(patch.object(host.agent, "terminal", side_effect=lambda folder: SimpleNamespace(cwd=folder)))
        self.server = host.ExclusiveServer(("127.0.0.1", 0), host.Handler)
        self.port = self.server.server_address[1]
        self.enterContext(patch.object(host, "HOSTS", {f"127.0.0.1:{self.port}"}))
        if sys.platform != "win32":
            def launch(command, cwd, output):
                return subprocess.Popen(shlex.split(command), cwd=cwd, stdout=output, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            self.enterContext(patch.object(host, "launch_job", launch))
            self.enterContext(patch.object(host, "kill_tree", lambda pid, **_: os.killpg(pid, signal.SIGTERM)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(host.transcript.clear)
        self.addCleanup(self.stop_remaining_jobs)

    def stop_remaining_jobs(self):
        for job in list(host.jobs.values()):
            if job["proc"] is not None:
                host.stop_background_job(job)
                self.wait_for(lambda: job["entry"].get("outcome"))

    def wait_for(self, condition):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            value = condition()
            if value:
                return value
            time.sleep(0.05)
        self.fail("The expected state did not appear.")

    def request(self, path, *, body=None, origin=True):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=8)
        headers = {"Origin": "http://127.0.0.1:8080"} if origin else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            conn.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def start(self, name, *, approve=True):
        project = self.root / name
        project.mkdir()
        (project / "index.html").write_text(name, encoding="utf-8")
        (project / "serve.py").write_text(SERVER, encoding="utf-8")
        session = host.agent.Session(str(project))
        host.agent.sessions[session.id] = session
        executable = sys.executable
        if sys.platform == "win32":
            command = "& '" + executable.replace("'", "''") + "' -u serve.py"
        else:
            command = shlex.quote(executable) + " -u serve.py"
        request = {"session": session.id, "project": str(project), "id": "manual", "command": command, "background": True}
        self.assertEqual(self.request("/agent/project-commands", body=request)[0], 200)
        approvals = self.wait_for(lambda: self.request("/pending")[1].get("pending"))
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]["cwd"], str(project))
        self.assertTrue(approvals[0]["background"])
        self.assertTrue(approvals[0]["require_approval"])
        before = set(host.jobs)
        self.assertEqual(self.request("/decide", body={"id": approvals[0]["id"], "decision": "allow" if approve else "deny"})[0], 200)
        self.wait_for(lambda: not session.running)
        if not approve:
            self.assertEqual(set(host.jobs), before)
            return None
        started = set(host.jobs) - before
        self.assertEqual(len(started), 1, session.entries[-1].get("result"))
        return started.pop()

    def test_successful_foreground_build_attaches_reported_output(self):
        project = self.root / "Build project"
        project.mkdir()
        artifact = project / "dist"
        artifact.mkdir()
        output = "Built fixture\nALTER_ARTIFACT: dist\n"
        entry = host.transcript.add(id="foreground", kind="run")

        def run(command, timeout, record, **options):
            self.assertEqual(options["cwd"], str(project))
            host.transcript.append(record, output)
            return output, 0, 0, False, str(project)

        with patch.object(host, "ask", return_value=("allow", entry)), patch.object(host.pages, "noticed", return_value=[]):
            _, failed, outcome = host.run_tool_with_outcome({"command": "build"}, None,
                SimpleNamespace(cwd=str(project), run=run), {"project": str(project), "session": "build"},
                owner="build", cwd=str(project))
        self.assertFalse(failed)
        self.assertEqual(outcome["exit_code"], 0)
        run_row, = self.request("/agent/overview")[1]["jobs"]
        self.assertEqual(run_row["artifacts"], [str(artifact)])
        self.assertEqual(self.request(f"/agent/job-output?job={run_row['id']}")[1]["output"], output)
        self.assertEqual(self.request("/agent/job-stop", body={"job": run_row["id"]})[0], 409)

    def test_approved_jobs_reconnect_and_stop_independently(self):
        self.start("Denied", approve=False)
        first = self.start("Preview A")
        second = self.start("Preview B")

        def ready():
            status, data = self.request("/agent/previews")
            self.assertEqual(status, 200)
            return {p["job"]: p for p in data["previews"]} if len(data["previews"]) == 2 else None

        previews = self.wait_for(ready)
        self.assertNotEqual(previews[first]["port"], previews[second]["port"])
        for jid, name in ((first, "Preview A"), (second, "Preview B")):
            self.assertEqual(previews[jid]["project"], str(self.root / name))
            self.assertEqual(previews[jid]["cwd"], str(self.root / name))
            with urlopen(previews[jid]["url"], timeout=2) as response:
                self.assertEqual(response.read().decode(), name)
        self.assertEqual(self.request("/agent/job-stop", body={"job": first}, origin=False)[0], 403)
        self.assertTrue(host.job_status(first, 5, owner=host.jobs[second]["owner"])[1])

        host.transcript.clear()  # A browser reconnect and a terminal reset use independent job logs.
        self.assertEqual(ready(), previews)
        output = self.request(f"/agent/job-output?job={first}")[1]
        self.assertTrue(output["truncated"])
        self.assertIn("Preview A READY", output["output"])
        self.assertEqual(self.request("/agent/job-stop", body={"job": first})[0], 200)
        self.wait_for(lambda: host.jobs[first]["entry"].get("outcome"))
        with self.assertRaises(URLError):
            urlopen(previews[first]["url"], timeout=2)
        with urlopen(previews[second]["url"], timeout=2) as response:
            self.assertEqual(response.read().decode(), "Preview B")
        self.assertEqual([p["job"] for p in self.request("/agent/previews")[1]["previews"]], [second])
        rows = {row["id"]: row for row in self.request("/agent/overview")[1]["jobs"]}
        self.assertTrue(rows[first]["stopped"])
        self.assertTrue(rows[second]["running"])
        self.assertEqual(rows[second]["artifacts"], [str(self.root / "Preview B" / "index.html")])
        self.assertEqual(self.request(f"/agent/job-output?job={first}")[0], 200)


if __name__ == "__main__":
    unittest.main()
