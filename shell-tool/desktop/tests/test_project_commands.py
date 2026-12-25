"""E03 command discovery and the Code request path, without a model."""

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "shell-tool"), str(ROOT / "research")]
import project_commands as commands
from benchmark_long_session import load_agent


class ProjectCommands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project = self.root / "first project"
        self.project.mkdir()
        self.other = self.root / "other project"
        self.other.mkdir()
        self.agent = load_agent(self.root)
        self.session = self.agent.Session(str(self.project))
        self.enterContext(patch.object(self.agent, "DATA", str(self.root / "sessions-data")))
        self.enterContext(patch.dict(self.agent.sessions, {self.session.id: self.session}, clear=True))

    def request(self, method="GET", *, root=None, **values):
        target = {"session": self.session.id, "project": str(root or self.project)}
        query = {key: [value] for key, value in target.items()} if method == "GET" else {}
        return self.agent.handle(method, "/agent/project-commands", query, {**target, **values} if method == "POST" else {})

    def test_discovers_root_and_separate_tests_directory_and_declared_node_scripts(self):
        (self.project / "test_stock.py").write_text("from unittest import TestCase\n", encoding="utf-8")
        (self.project / "tests").mkdir()
        (self.project / "tests" / "test_orders.py").write_text("import unittest\n", encoding="utf-8")
        (self.project / "package.json").write_text(json.dumps({"scripts": {
            "test": "node test.js", "build": "node build.js", "dev": "node app.js", "start": "", "other": "skip"
        }}), encoding="utf-8")
        status, reply = self.request()
        self.assertEqual((status, reply["cwd"]), (200, str(self.project)))
        self.assertEqual([(row["command"], row["background"]) for row in reply["commands"]], [
            ("python -B -m unittest -v", False), ("python -B -m unittest discover -s tests -v", False),
            ("npm.cmd run test", False), ("npm.cmd run build", False), ("npm.cmd run dev", True),
        ])

    def test_empty_and_malformed_projects_offer_no_discovered_commands(self):
        (self.project / "test_stock.py").write_text("import pytest\n", encoding="utf-8")
        (self.project / "package.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(self.request()[1]["commands"], [])
        (self.project / "package.json").write_text('{"scripts":["test"]}', encoding="utf-8")
        self.assertEqual(self.request()[1]["commands"], [])

    def test_browse_filters_folder_names_and_returns_breadcrumbs(self):
        for name in (".git", "__pycache__", "Alpha", "Beta"):
            (self.project / name).mkdir()
        (self.project / "notes.txt").write_text("sample", encoding="utf-8")
        status, result = self.agent.handle("GET", "/agent/browse", {
            "path": [str(self.project)], "hide_clutter": ["1"],
        }, {})
        self.assertEqual(status, 200)
        self.assertEqual(result["dirs"], ["Alpha", "Beta"])
        self.assertTrue(result["is_git"])
        self.assertEqual(result["crumbs"][-1], {"label": self.project.name, "path": str(self.project)})
        self.assertEqual(result["parent"], str(self.root))
        for filtered, expected in (("ALP", ["Alpha"]), (".git", [".git"])):
            _, found = self.agent.handle("GET", "/agent/browse", {"path": [str(self.project)], "q": [filtered]}, {})
            self.assertEqual(found["dirs"], expected)

    def test_tool_discovery_groups_commands_without_running_tools(self):
        (self.project / "compose.yaml").write_text("services: {api: {image: nginx}, 'x; bad': {image: nginx}}\n", encoding="utf-8")
        (self.project / "compose.override.yaml").write_text("services:\n  worker: {image: nginx}\n", encoding="utf-8")
        (self.project / "mise.toml").write_text(
            '[tools]\nnode = "22"\n[env]\nTOKEN = "kept-local"\n[tasks]\ncheck = "echo mise-ok"\n'
            '[tasks.hidden]\nhide = true\nrun = "echo hidden"\n', encoding="utf-8")
        (self.project / ".mise.local.toml").write_text('[tools]\nnode = "24"\n', encoding="utf-8")
        (self.project / "Taskfile.yml").write_text(
            'version: "3"\ntasks:\n  on: {cmds: [echo task-ok]}\n  hidden: {internal: true}\n', encoding="utf-8")
        with patch.object(commands.shutil, "which", side_effect=lambda name: name if name != "mise" else None), \
                patch.object(self.agent.threading, "Thread") as thread:
            status, result = self.request()
        thread.assert_not_called()
        self.assertEqual(status, 200)
        deps = {row["label"]: row for row in result["requirements"]}
        self.assertEqual(list(deps), ["Docker Compose", "mise", "Taskfile"])
        self.assertEqual(deps["Docker Compose"]["files"], ["compose.yaml", "compose.override.yaml"])
        self.assertEqual(deps["mise"]["details"], ["node · 24"])
        self.assertFalse(deps["mise"]["on_path"])
        self.assertNotIn("kept-local", json.dumps(result))
        by_command = {row["command"]: row for row in result["commands"]}
        yaml_ready = commands.yaml is not None
        self.assertEqual("task on" in by_command, yaml_ready)
        self.assertEqual("docker compose -f compose.yaml -f compose.override.yaml logs --tail 100 worker" in by_command, yaml_ready)
        self.assertEqual(by_command["mise run check"]["source"], "mise.toml")
        self.assertEqual(by_command["docker compose -f compose.yaml -f compose.override.yaml up -d"]["background"], False)
        self.assertIn("task --list-all", by_command)
        self.assertNotIn("task hidden", by_command)
        self.assertNotIn("mise run hidden", by_command)
        self.assertFalse(any("x; bad" in command for command in by_command))

    def test_missing_yaml_and_malformed_configuration_keep_basic_commands(self):
        (self.project / "compose.yml").write_text("services: [", encoding="utf-8")
        (self.project / "Taskfile.yaml").write_text("tasks: [", encoding="utf-8")
        (self.project / "mise.toml").write_text("[invalid", encoding="utf-8")
        for parser in (commands.yaml, None):
            with patch.object(commands, "yaml", parser):
                status, result = self.request()
            self.assertEqual(status, 200)
            self.assertTrue(all(row["issues"] for row in result["requirements"]))
            self.assertIn("mise tasks ls", [row["command"] for row in result["commands"]])
            self.assertIn("task --list-all", [row["command"] for row in result["commands"]])
            self.assertIn("docker compose -f compose.yml config --quiet", [row["command"] for row in result["commands"]])

    def test_changed_mise_recipe_is_stale_and_current_recipe_still_requires_approval(self):
        path = self.project / "mise.toml"
        path.write_text('[tasks]\ncheck = "echo before"\n', encoding="utf-8")
        read_recipe = lambda: next(row for row in self.request()[1]["commands"] if row["command"] == "mise run check")
        old = read_recipe()
        path.write_text('[tasks]\ncheck = "echo after"\n', encoding="utf-8")
        current = read_recipe()
        self.assertNotEqual(old["id"], current["id"])
        host = SimpleNamespace(run_tool_with_outcome=Mock(return_value=("after", False, {"exit_code": 0})), log=Mock())
        with patch.object(self.agent, "H", host), patch.object(self.agent, "terminal", return_value=object()), \
                patch.object(self.agent.threading, "Thread") as thread:
            self.assertEqual(self.request("POST", id=old["id"], command=old["command"])[0], 409)
            self.assertEqual(self.request("POST", id=current["id"], command="mise run other")[0], 409)
            thread.assert_not_called()
            self.assertEqual(self.request("POST", id=current["id"], command=current["command"], background=True)[0], 200)
            worker = thread.call_args.kwargs
            worker["target"](*worker["args"])
        args, _, _, approval = host.run_tool_with_outcome.call_args.args
        self.assertEqual(args["command"], "mise run check")
        self.assertFalse(args["background"])
        self.assertTrue(approval["require_approval"])
        self.assertEqual(host.run_tool_with_outcome.call_args.kwargs["cwd"], str(self.project))

    def test_stale_folder_stale_preset_and_plan_mode_cannot_start(self):
        with patch.object(self.agent.threading, "Thread") as thread:
            self.assertEqual(self.request(root=self.other)[0], 409)
            self.assertEqual(self.request("POST", root=self.other, id="manual", command="Get-Location")[0], 409)
            self.assertEqual(self.request("POST", id="npm-test", command="npm.cmd run test")[0], 409)
            self.session.mode = "plan"
            self.assertEqual(self.request("POST", id="manual", command="Get-Location")[0], 409)
            thread.assert_not_called()

    def test_manual_fallback_uses_approval_and_pins_working_folder(self):
        terminal = SimpleNamespace(cwd=str(self.other))
        outcome = {"exit_code": 1, "failed": True, "cwd": str(self.project)}
        host = SimpleNamespace(run_tool_with_outcome=Mock(return_value=("fixture assertion failed", True, outcome)), log=Mock())
        with patch.object(self.agent, "H", host), patch.object(self.agent, "terminal", return_value=terminal), \
                patch.object(self.agent.threading, "Thread") as thread:
            self.assertEqual(self.request("POST", id="manual", command="Get-Location")[0], 200)
            self.assertEqual(self.request("POST", id="manual", command="Get-Location")[0], 409)
            worker = thread.call_args.kwargs
            worker["target"](*worker["args"])
        args, _, shell, approval = host.run_tool_with_outcome.call_args.args
        self.assertEqual((args["command"], args["background"], shell.cwd), ("Get-Location", False, str(self.other)))
        self.assertEqual(host.run_tool_with_outcome.call_args.kwargs["cwd"], str(self.project))
        self.assertEqual(approval["session"], self.session.id)
        self.assertTrue(approval["require_approval"])
        entry = self.session.entries[-1]
        self.assertEqual((entry["status"], entry["outcome"]["exit_code"]), ("error", 1))
        self.assertFalse(self.session.running)


@unittest.skipUnless(sys.platform == "win32", "requires the Windows PowerShell host")
class WindowsProjectCommand(unittest.TestCase):
    def test_project_command_starts_in_the_approved_folder_after_terminal_moves(self):
        import terminal_host as host

        with tempfile.TemporaryDirectory() as directory:
            approved = Path(directory).resolve()
            drift = approved / "other"
            drift.mkdir()
            shell = host.Session(cwd=str(drift))
            self.addCleanup(lambda: host.kill_tree(shell.p.pid) if shell.p.poll() is None else None)
            entry = host.transcript.add(id="e03-cwd-test")
            with patch.object(host, "ask", return_value=("allow", entry)) as ask:
                text, failed, outcome = host.run_tool_with_outcome(
                    {"command": "(Get-Location).Path"}, None, shell, {"require_approval": True}, cwd=str(approved))
            self.assertEqual(os.path.normcase(ask.call_args.args[5]["cwd"]), os.path.normcase(str(approved)))
            self.assertFalse(failed, text)
            self.assertEqual(os.path.normcase(outcome["cwd"]), os.path.normcase(str(approved)))


if __name__ == "__main__":
    unittest.main()
