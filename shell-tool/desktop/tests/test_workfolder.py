"""test_workfolder.py - the folder Chat works in: what may be picked, relative paths, the notes file, the picker's listing, the terminal
moving there, find_files looking there, and the card saying when a change is outside it. Uses a temporary settings file and temporary
folders; the person's own setting and files are never touched.

    python -I test_workfolder.py
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import terminal_host as H           # noqa: E402
import files as F                   # noqa: E402

WF = H.workfolder


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=os.path.expanduser("~"))     # in the user folder, where the file tools may work
        self.addCleanup(t.cleanup)
        self.dir = os.path.realpath(t.name)
        old = WF.FILE, WF.H, H.log
        self.addCleanup(lambda: (setattr(WF, "FILE", old[0]), setattr(WF, "H", old[1]), setattr(H, "log", old[2])))
        WF.FILE, H.log = os.path.join(self.dir, "work-folder.json"), lambda *a: None
        WF.H = None
        self.proj = os.path.join(self.dir, "proj")
        os.makedirs(os.path.join(self.proj, "src"))
        os.makedirs(os.path.join(self.proj, ".git"))
        os.makedirs(os.path.join(self.proj, "node_modules"))


class Picking(Base):
    def test_none_at_first(self):
        self.assertIsNone(WF.get())
        self.assertEqual(WF.state()["path"], None)
        self.assertEqual(WF.resolve("a.txt"), "a.txt")

    def test_set_and_clear_keeps_a_recent_list(self):
        s, err = WF.set_path(self.proj)
        self.assertIsNone(err)
        self.assertEqual((s["path"], s["name"]), (self.proj, "proj"))
        other = os.path.join(self.proj, "src")
        WF.set_path(other)
        self.assertEqual(WF.get(), other)
        self.assertIn(self.proj, WF.state()["recent"])
        WF.set_path(None)
        self.assertIsNone(WF.get())
        self.assertEqual(WF.state()["recent"][:2], [other, self.proj])

    def test_refused(self):
        for p, why in ((os.path.join(self.dir, "nope"), "does not exist"), ("C:\\", "whole drive"), (os.environ["SystemRoot"], "Windows"),
                       (os.path.join(os.path.expanduser("~"), "AppData"), "AppData"), ("relative\\path", "does not exist")):
            code, out = WF.handle("POST", "/workfolder/set", lambda k: "", {"path": p})
            self.assertEqual(code, 400, p)
            self.assertIn(why, out["error"], p)
        self.assertEqual(WF.handle("POST", "/workfolder/set", lambda k: "", {"path": 5})[0], 400)
        self.assertIsNone(WF.get())

    def test_a_folder_that_is_gone_is_none(self):
        gone = os.path.join(self.dir, "gone")
        os.makedirs(gone)
        WF.set_path(gone)
        os.rmdir(gone)
        self.assertIsNone(WF.get())


class Paths(Base):
    def test_relative_paths_are_inside(self):
        WF.set_path(self.proj)
        self.assertEqual(WF.resolve("src\\a.html"), os.path.join(self.proj, "src", "a.html"))
        self.assertEqual(WF.resolve("D:\\x\\a.html"), "D:\\x\\a.html")
        self.assertTrue(WF.inside(os.path.join(self.proj, "src")))
        self.assertTrue(WF.inside(self.proj))
        self.assertFalse(WF.inside(self.proj + "-other"))
        self.assertFalse(WF.inside(self.dir))

    def test_file_tools_take_a_relative_path_and_only_say_to_pick_a_folder_without_one(self):
        with self.assertRaises(F.FileError) as e:
            F.place("src")
        self.assertIn("pick a working folder", str(e.exception))
        WF.set_path(self.proj)
        self.assertEqual(F.place("src"), os.path.join(self.proj, "src"))

    def test_the_picked_folder_opens_its_place_but_not_windows(self):
        outside = "C:\\alter-wf-test-not-there"
        self.assertIn("Windows drive", F.off_limits(outside))
        WF.H = None
        with open(WF.FILE, "w", encoding="utf-8") as f:              # as if picked; the folder itself need not exist for this check
            f.write('{"path": "%s"}' % self.proj.replace("\\", "\\\\"))
        self.assertIsNone(F.off_limits(os.path.join(self.proj, "src")))
        self.assertIn("Windows", F.off_limits(os.path.join(os.environ["SystemRoot"], "x")))

    def test_find_files_looks_in_the_folder(self):
        with open(os.path.join(self.proj, "src", "page-wf-test.html"), "w") as f:
            f.write("<p>")
        WF.set_path(self.proj)
        text = F.find({"name": "page-wf-test"})
        self.assertIn("page-wf-test.html", text)

    def test_a_change_outside_the_folder_says_so_on_the_card(self):
        WF.set_path(os.path.join(self.proj, "src"))
        a = os.path.join(self.proj, "a.txt")
        with open(a, "w") as f:
            f.write("x")
        shown = {}

        class Host:
            @staticmethod
            def ask(flat, why, bg, cid, extra=None, key=None):
                shown["rows"] = extra["steps"]
                return ("deny", None)
        old = F.H
        self.addCleanup(lambda: setattr(F, "H", old))
        F.H = Host
        text, bad, _ = F.tool("change_files", {"changes": [{"do": "rename", "path": a, "to": "b.txt"}]}, "chat")
        self.assertTrue(bad, text)
        self.assertIn("Outside your working folder", shown["rows"][0]["what"])
        WF.set_path(self.proj)
        F.tool("change_files", {"changes": [{"do": "rename", "path": a, "to": "b.txt"}]}, "chat")
        self.assertNotIn("Outside", shown["rows"][0]["what"])


class Notes(Base):
    def test_notes_file_in_order_and_capped(self):
        self.assertEqual(WF.notes(self.proj), (None, ""))
        with open(os.path.join(self.proj, "CLAUDE.md"), "w", encoding="utf-8") as f:
            f.write("Use tabs.")
        self.assertEqual(WF.notes(self.proj), ("CLAUDE.md", "Use tabs."))
        with open(os.path.join(self.proj, "STRATA.md"), "w", encoding="utf-8") as f:
            f.write("x" * (WF.NOTES_MAX + 50))
        name, text = WF.notes(self.proj)
        self.assertEqual(name, "STRATA.md")
        self.assertLess(len(text), WF.NOTES_MAX + 60)
        self.assertIn("left out", text)
        WF.set_path(self.proj)
        self.assertEqual(WF.state()["notes_file"], "STRATA.md")


class Listing(Base):
    def test_lists_folders_only_without_hidden_ones(self):
        with open(os.path.join(self.proj, "f.txt"), "w") as f:
            f.write("x")
        code, d = WF.handle("GET", "/workfolder/list", lambda k: self.proj if k == "path" else "", {})
        self.assertEqual(code, 200)
        self.assertEqual([x["name"] for x in d["folders"]], ["src"])
        self.assertEqual(d["parent"], self.dir)
        self.assertTrue(d["can_use"])

    def test_start_is_this_pc(self):
        d = WF.listing("")
        self.assertIsNone(d["path"])
        self.assertIn("C:\\", [x["path"] for x in d["folders"]])
        self.assertFalse(WF.listing("C:\\")["can_use"])
        self.assertEqual(WF.handle("GET", "/workfolder/list", lambda k: os.path.join(self.dir, "nope"), {})[0], 400)


class Terminal(Base):
    def test_the_terminal_moves_there_before_its_next_command(self):
        H.session = H.Session()
        self.addCleanup(lambda: H.session.p and H.kill_tree(H.session.p.pid))
        WF.H = H
        WF.set_path(self.proj)
        out, code, errors, _ = H.session.run("(Get-Location).ProviderPath", 30, H.transcript.add(id="t", kind="run", command="", cwd="", status="running"))
        self.assertEqual(out.strip().lower(), self.proj.lower())
        self.assertEqual(H.session.cwd, self.proj)
        WF.set_path(None)                                             # cleared: back to the user folder
        out, *_ = H.session.run("(Get-Location).ProviderPath", 30, H.transcript.add(id="t2", kind="run", command="", cwd="", status="running"))
        self.assertEqual(out.strip().lower(), os.path.expanduser("~").lower())

    def test_a_new_terminal_starts_there(self):
        WF.set_path(self.proj)
        s = H.Session()
        self.addCleanup(lambda: s.p and H.kill_tree(s.p.pid))
        self.assertEqual(s.cwd, self.proj)


if __name__ == "__main__":
    unittest.main(verbosity=1)
