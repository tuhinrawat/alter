import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / entry) for entry in ("", "shell-tool", "switcher", "ui-patch", "remote")]
import artifacts
import gateway
import pages
import workspace
import apply_ui_patch as ui


class Output(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_workspace_repairs_stock_and_incomplete_pages(self):
        web = self.root / "0.1.89" / "serve" / "web"
        web.mkdir(parents=True)
        index = web / "index.html"
        stock = ('<head><link rel="stylesheet" href="web/app.css"></head><body>'
                 '<script src="web/app.js"></script><script src="web/chatstore.js"></script></body>')
        index.write_text(stock, encoding="utf-8")
        with patch.object(ui, "web_dirs", return_value=[web]):
            self.assertIsNone(workspace.installed_web())
            self.assertEqual(workspace.installed_web(repair=True), web)
            current = index.read_text(encoding="utf-8")
            older = current.replace('<script src="web/richtext-chapters.js"></script>\n', "")
            index.write_text(older.replace(ui.JS_TAG.splitlines()[0],
                                            ui.JS_TAG.splitlines()[0] + '\n<script src="/web/richtext-build.js?old"></script>'),
                             encoding="utf-8")
            self.assertIsNone(workspace.installed_web())
            self.assertEqual(workspace.installed_web(repair=True), web)
            self.assertEqual(index.read_text(encoding="utf-8").count("richtext-build.js"), 1)
            self.assertEqual(ui.apply(web), "updated files")
            ui.undo(web)
            self.assertEqual(index.read_text(encoding="utf-8"), stock)

    def test_remote_workspace_allows_only_saved_preview_frames(self):
        stock = "frame-src 'none'"
        with patch.object(gateway, "TEST", False):
            self.assertEqual(gateway.preview_policy(stock, "pc.tailnet.ts.net"),
                             "frame-src https://pc.tailnet.ts.net/th/pages/content/")
            self.assertEqual(gateway.preview_policy(stock, "pc.tailnet.ts.net; img-src *"), stock)
            self.assertEqual(gateway.preview_policy(stock, "127.0.0.1:8095"), stock)
            other = "frame-src 'none'; object-src 'none'"
            self.assertEqual(gateway.preview_policy(other, "pc.tailnet.ts.net"), other)

    def test_remote_preview_is_sandboxed_and_keeps_relative_assets(self):
        with patch.object(pages, "shown", []):
            html = self.root / "preview.html"
            css = self.root / "local.css"
            other = self.root / "other.html"
            html.write_bytes(b'<link rel="stylesheet" href="local.css"><b>Preview</b>')
            css.write_bytes(b"b{color:teal}")
            other.write_bytes(b"Other")
            page = pages.show(html, private=True)
            route = "/" + page["id"]
            data, kind, policy = pages.content(route + "/preview.html", remote=True)
            self.assertIn(b"Preview", data)
            self.assertIn("text/html", kind)
            self.assertIn("sandbox allow-scripts", policy)
            self.assertIn("frame-ancestors 'self'", policy)
            self.assertIn("connect-src 'none'", policy)
            self.assertNotIn("https:", policy)
            self.assertEqual(pages.content(route + "/local.css", remote=True)[0], b"b{color:teal}")
            self.assertIsNone(pages.content(route + "/other.html", remote=True))
            self.assertIsNone(pages.content(route + "/%2E%2E/local.css", remote=True))

    def test_download_accepts_a_registered_output_id(self):
        with patch.object(artifacts, "INDEX", self.root / "registry.json"):
            output = self.root / "report.pdf"
            output.write_bytes(b"test")
            card = artifacts.record(output)
            self.assertEqual(artifacts.download(card["id"]), (b"test", "report.pdf"))
            self.assertIsNone(artifacts.download(str(output)))
            output.unlink()
            self.assertIsNone(artifacts.download(card["id"]))


if __name__ == "__main__":
    unittest.main()
