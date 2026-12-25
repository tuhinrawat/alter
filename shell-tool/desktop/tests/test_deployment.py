"""Checks for the update verifier's source identifiers and deployed browser stamp."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "turbo")]
import deployment
import turbo

P = turbo.P
STOCK_PAGE = '<link rel="stylesheet" href="web/app.css">\n<script src="web/app.js"></script>\n'


class Deployment(unittest.TestCase):
    def test_host_identity_tracks_runtime_sources_independently_of_ui(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("alter_paths.py", "deployment.py", "shell-tool/terminal_host.py",
                         "shell-tool/desktop/web.py", "ui-patch/richtext.js"):
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("old", encoding="utf-8")
            startup = deployment.host_revision(root)
            (root / "ui-patch/richtext.js").write_text("new UI", encoding="utf-8")
            self.assertEqual(deployment.host_revision(root), startup)
            (root / "shell-tool/desktop/web.py").write_text("new host", encoding="utf-8")
            self.assertNotEqual(deployment.host_revision(root), startup)

    def test_patch_migrates_previous_page_and_checks_index_and_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            web = Path(folder) / "1.0" / "serve" / "web"
            web.mkdir(parents=True)
            index = web / "index.html"
            index.write_text(STOCK_PAGE + P.CSS_TAG + '\n<script src="web/richtext.js"></script>', encoding="utf-8")
            (web / P.BACKUP).write_text(STOCK_PAGE, encoding="utf-8")
            initial = P.build_metadata()
            self.assertEqual(P.apply(web, initial), "repaired")
            self.assertEqual(index.read_text(encoding="utf-8").count(P.BUILD_FILE), 1)
            self.assertEqual((web / P.BUILD_FILE).read_text(encoding="utf-8"), P.build_script(initial))
            with patch.object(P, "web_dirs", return_value=[web]):
                self.assertEqual(turbo.check_ui(initial), [])
                changed = {**initial, "host": "0" * 64}
                self.assertEqual(turbo.check_ui(changed), [("1.0", "page build information is missing or older")])
                self.assertEqual(P.apply(web, changed), "updated files")
                self.assertEqual(turbo.check_ui(changed), [])
                (web / "richtext-computer.js").write_text("old UI", encoding="utf-8")
                self.assertEqual(turbo.check_ui(changed), [("1.0", "richtext-computer.js is missing or older")])
            P.undo(web)
            self.assertFalse((web / P.BUILD_FILE).exists())
            self.assertEqual(index.read_text(encoding="utf-8"), STOCK_PAGE)
            self.assertEqual(P.apply(web, initial), "added")


if __name__ == "__main__":
    unittest.main()
