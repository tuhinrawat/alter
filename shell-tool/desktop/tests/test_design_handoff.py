"""A Code design handoff stages text without writing to either project."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "shell-tool"), str(ROOT / "research")]
from benchmark_long_session import load_agent


class DesignHandoff(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.agent = load_agent(self.root)
        self.source = self.root / "app"
        self.source.mkdir()
        self.session = self.agent.Session(str(self.source))
        self.entry = self.session.add(kind="tool", name="stage_design_pattern")
        self.library = self.root / "design-language"
        self.library.mkdir()
        self.skill = self.library / "SKILL.md"
        self.skill.write_text("---\nname: design-language\n---\n\n# Library\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.library)], check=True, capture_output=True)

    def test_stage_stores_the_editable_draft_without_a_project_edit(self):
        original = self.skill.read_bytes()
        args = {"title": "Picker", "pattern": "**Recent** rows show the project name and path."}
        message, ok = self.agent.do_tool(self.session, "stage_design_pattern", args, "call", self.entry)
        self.assertTrue(ok)
        self.assertIn("Open in design library", message)
        self.assertEqual(self.entry["design_handoff"], args)
        self.assertEqual(self.session.changes, [])
        self.assertEqual(list(self.source.iterdir()), [])
        self.assertEqual(self.skill.read_bytes(), original)

    def test_stage_rejects_oversized_data_and_helper_sessions(self):
        args = {"title": "Picker", "pattern": "a" * 8001}
        self.assertFalse(self.agent.do_tool(self.session, "stage_design_pattern", args, "call", self.entry)[1])
        args["pattern"] = "A reusable pattern"
        self.session.kind = "worker"
        self.assertFalse(self.agent.do_tool(self.session, "stage_design_pattern", args, "call", self.entry)[1])
        self.assertNotIn("design_handoff", self.entry)

    def test_open_accepts_a_library_clone_and_rejects_a_regular_project_or_installed_copy(self):
        installed = self.root / "installed"
        installed.mkdir()
        (installed / "SKILL.md").write_bytes(self.skill.read_bytes())
        with patch.object(self.agent, "remember") as remember:
            for root in (self.source, installed):
                status, _ = self.agent.handle("POST", "/agent/open", {}, {"path": str(root), "design_library": True})
                self.assertEqual(status, 400)
            remember.assert_not_called()
            with patch.object(self.agent, "project_info", return_value={"root": str(self.library)}):
                status, _ = self.agent.handle("POST", "/agent/open", {}, {"path": str(self.library), "design_library": True})
            self.assertEqual(status, 200)
            remember.assert_called_once_with(str(self.library))
        self.skill.write_text("---\nname: unrelated\n---\n", encoding="utf-8")
        self.assertFalse(self.agent.is_design_library(str(self.library)))


if __name__ == "__main__":
    unittest.main()
