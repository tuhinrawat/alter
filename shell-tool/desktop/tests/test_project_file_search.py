"""Exercise the Files panel search and its existing read-only viewer endpoint."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "shell-tool"), str(ROOT / "research")]
from benchmark_long_session import load_agent


class ProjectFileSearch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.agent = load_agent(self.root)
        self.enterContext(patch.object(self.agent, "recent", return_value=[{"root": str(self.project)}]))

    def put(self, name, text):
        file = self.project / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def request(self, route="file-search", **values):
        params = {"project": str(self.project), **values}
        return self.agent.handle("GET", "/agent/" + route, {k: [v] for k, v in params.items()}, {})

    def test_same_name_matches_resolve_to_the_right_file_and_line(self):
        self.put("north/policy.json", b'{\r\n  "reorder_floor": 12\r\n}\r\n')
        self.put("west/policy.json", '{\n\n  "REORDER_FLOOR": 18\n}\n')
        self.put(".git/skip.txt", "reorder_floor")
        self.put("node_modules/skip.txt", "reorder_floor")
        self.put("skip.bin", b"\0reorder_floor")
        code, payload = self.request(query="reorder_floor")
        self.assertEqual(code, 200)
        self.assertEqual([(h["path"], h["line"]) for h in payload["matches"]], [
            ("north/policy.json", 2), ("west/policy.json", 3),
        ])
        for hit, value in zip(payload["matches"], (12, 18)):
            code, file = self.request("file", path=hit["path"])
            self.assertEqual(code, 200)
            self.assertIn(str(value), hit["snippet"])
            self.assertEqual(hit["snippet"], file["text"].split("\n")[hit["line"] - 1].strip())

    def test_file_names_and_literal_text(self):
        self.put("north/policy[1].txt", "Special phrase [literally] here")
        self.put("west/policy2.txt", "literally")
        self.assertEqual(self.request(query="POLICY[1]", mode="name")[1]["matches"], [{"path": "north/policy[1].txt"}])
        self.assertEqual(len(self.request(query="[literally]")[1]["matches"]), 1)
        self.assertEqual(self.request(query="  ")[0], 400)
        self.assertEqual(self.request(query="valid", mode="unexpected")[0], 400)

    def test_scope_excludes_other_folders_and_links(self):
        outside = self.root / "other"
        outside.mkdir()
        (outside / "secret.txt").write_text("term outside", encoding="utf-8")
        self.assertEqual(self.request(query="term", project=str(outside))[0], 403)
        try:
            (self.project / "file-link.txt").symlink_to(outside / "secret.txt")
            (self.project / "folder-link").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Creating symlinks is unavailable on this machine")
        self.assertEqual(self.request(query="term")[1]["matches"], [])

    def test_result_limit_and_large_file_use_the_viewer_boundary(self):
        self.put("many.txt", "term\n" * 140)
        code, payload = self.request(query="term")
        self.assertEqual((code, len(payload["matches"]), payload["limit"]), (200, 100, "matches"))
        self.put("large.txt", "x" * 410_000 + "unseen-tail")
        self.put("long-line.txt", "x" * 400 + "later on the line")
        self.assertEqual(self.request(query="unseen-tail")[1]["matches"], [])
        payload = self.request(query="later on the line")[1]
        self.assertEqual(payload["shortened"], 1)
        self.assertIn("later on the line", payload["matches"][0]["snippet"])


if __name__ == "__main__":
    unittest.main()
