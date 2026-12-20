"""test_files.py - finding and changing files in a throwaway folder, the undo (also out of the Recycle Bin), and the settings list. No real file or setting is changed."""
import os
import sys
import tempfile
import time
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402,F401
import files as F              # noqa: E402
import pc_settings as S        # noqa: E402


class Base(unittest.TestCase):
    def put(self, where, name, value):
        old = getattr(where, name)
        setattr(where, name, value)
        self.addCleanup(setattr, where, name, old)

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=os.path.expanduser("~"), prefix="alter-test-")      # in the person's folder, as real files are
        self.addCleanup(t.cleanup)
        self.top, self.cards, self.say = os.path.realpath(t.name), [], "allow"
        self.put(F, "JOURNAL", os.path.join(self.top, "undo-log"))

        def ask(flat, why, bg, call_id, extra=None, key=None, **k):
            self.cards.append(extra["steps"])
            return self.say, None
        host = type("Host", (), {"ask": staticmethod(ask)})
        self.put(F, "H", host)
        self.put(S, "H", host)

    def file(self, name, text="x", age=0):
        p = os.path.join(self.top, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        at = time.time() - age * 86400
        os.utime(p, (at, at))
        return p

    def tree(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.top) for d, _, fs in os.walk(self.top) for f in fs if "undo-log" not in d)

    def change(self, **a):
        return F.tool("change_files", a, "chat")


class Files(Base):
    def test_sort_and_undo(self):
        for n in ("a.jpg", "b.pdf", "c.xyz", "d.crdownload", "e.lnk", "sub\\inner.pdf", "Pictures\\a.jpg"):
            self.file(n, n)
        before = self.tree()
        text, bad, private = self.change(sort_folder=self.top, sort_by="type")
        self.assertFalse(bad, text)
        self.assertTrue(private and text.startswith("PRIVATE"))
        self.assertEqual(self.tree(), sorted(["Documents\\b.pdf", "Other\\c.xyz", "Pictures\\a (2).jpg", "Pictures\\a.jpg", "d.crdownload", "e.lnk", "sub\\inner.pdf"]))
        with open(os.path.join(self.top, "Pictures", "a.jpg"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "Pictures\\a.jpg")                      # the one that was there was not overwritten
        self.assertIn("a.jpg  →  a (2).jpg", "\n".join(r["text"] for r in self.cards[0]))
        text, bad, _ = self.change(undo=True)
        self.assertFalse(bad, text)
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.top, "Other")))       # the folders it made are gone, the one that was there stays
        self.assertIn("nothing to undo", self.change(undo=True)[0])

    def test_declined_changes_nothing(self):
        self.file("a.jpg")
        self.say = "deny"
        text, bad, _ = self.change(sort_folder=self.top)
        self.assertTrue(bad and "declined" in text)
        self.assertEqual(self.tree(), ["a.jpg"])

    def test_changes_one_by_one(self):
        a, b, c = self.file("a.txt"), self.file("b.txt"), self.file("keep\\c.txt")
        text, bad, _ = self.change(changes=[{"do": "rename", "path": a, "to": "B.txt"}, {"do": "move", "path": c, "to": self.top + "\\new\\deep"}, {"do": "new_folder", "path": self.top + "\\empty"}])
        self.assertFalse(bad, text)
        self.assertEqual(self.tree(), ["B (2).txt", "b.txt", "new\\deep\\c.txt"])
        self.assertTrue(os.path.isdir(self.top + "\\empty"))
        self.change(undo=True)
        self.assertEqual(self.tree(), ["a.txt", "b.txt", "keep\\c.txt"])
        self.assertFalse(self.change(changes=[{"do": "rename", "path": b, "to": "B.TXT"}])[1])                      # only the case changes
        self.assertIn("B.TXT", os.listdir(self.top))

    def test_recycle_and_back(self):
        a, b = self.file("bin me.txt", "first"), self.file("stay.txt")
        text, bad, _ = self.change(changes=[{"do": "recycle", "path": a}])
        self.assertFalse(bad, text)
        self.assertEqual(self.tree(), ["stay.txt"])
        text, bad, _ = self.change(undo=True)
        self.assertFalse(bad, text)
        with open(a, encoding="utf-8") as f:
            self.assertEqual(f.read(), "first")
        self.assertTrue(os.path.exists(b))

    def test_a_file_that_changed_meanwhile_stays(self):
        a = self.file("a.jpg")
        self.put(F.H, "ask", staticmethod(lambda *x, **k: (self.file("a.jpg", "newer text"), ("allow", None))[1]))
        text, bad, _ = self.change(sort_folder=self.top)
        self.assertTrue(bad and "changed after you were asked" in text, text)
        self.assertTrue(os.path.exists(a))

    def test_open_in_a_program(self):
        a, _ = self.file("a.jpg"), self.file("b.jpg")
        with open(a, "rb"):
            text, bad, _ = self.change(sort_folder=self.top)
        self.assertTrue(bad and "a.jpg: it is open in a program" in text and "1 of 2" in text, text)

    def test_places_that_are_off_limits(self):
        home = os.path.expanduser("~")
        for p in (r"C:\Windows\System32\drivers\etc\hosts", r"C:\Program Files\x.txt", home + r"\AppData\Local\x", home + r"\.ssh\id_rsa", F.ROOT + r"\brief.json", r"C:\Users\Public\x.txt", r"\\server\share\x", "notes.txt", r"Downloads\..\..\..\Windows\win.ini",
                  self.top + r"\a.txt:stream"):
            text, bad, _ = self.change(changes=[{"do": "recycle", "path": p}])
            self.assertTrue(bad and "Nothing was changed" in text, p + " -> " + text)
        for c in ({"do": "recycle", "path": home}, {"do": "move", "path": "Downloads", "to": self.top}, {"do": "recycle", "path": "C:\\"}, {"do": "shred", "path": self.file("a")}, {"do": "rename", "path": self.file("b"), "to": "..\\b"}, {"do": "rename", "path": self.file("c"), "to": "con.txt"}):
            self.assertTrue(self.change(changes=[c])[1], c)
        d = self.top + "\\d"
        os.makedirs(d)
        self.assertIn("into itself", self.change(changes=[{"do": "move", "path": d, "to": d + "\\e"}])[0])
        self.assertEqual(self.cards, [])                                       # none of them even reached a card

    def test_find(self):
        self.file("Rent agreement 2025.pdf", "x" * 5000, 10)
        self.file("sub\\rent note.txt", age=400)
        self.file(".hidden\\rent secret.pdf")
        text, bad, private = F.tool("find_files", {"name": "rent", "folder": self.top}, "chat")
        self.assertTrue(private and "2 found" in text and "secret" not in text, text)
        for a, want in (({"name": "agreement rent"}, 1), ({"name": "*.txt"}, 1), ({"kind": "Documents"}, 2), ({"kind": "pdf"}, 1), ({"changed_within_days": 30}, 1), ({"older_than_days": 30}, 1), ({"larger_than_mb": 1}, 0), ({"kind": "folder", "name": "su"}, 1)):
            self.assertIn(f"{want} found", F.tool("find_files", {**a, "folder": self.top}, "chat")[0], a)


class Settings(Base):
    def test_read_all(self):
        text, bad, _ = S.tool({}, "chat")
        self.assertFalse(bad)
        self.assertEqual(len(text.splitlines()), len(S.SETTINGS))
        self.assertNotIn("not known", text.replace("volume: not known", "").replace("mute: not known", ""))
        self.assertEqual(self.cards, [])

    def test_set_asks_reads_back_and_tells_the_old_value(self):
        self.put(S, "packaged", lambda: False)
        held = {"v": 40}
        self.put(S, "SETTINGS", {"volume": {"kind": (0, 100), "unit": "%", "get": lambda: held["v"], "set": lambda v: held.update(v=v)}, "stuck": {"kind": "on or off", "get": lambda: False, "set": lambda v: None}})
        self.assertEqual(S.tool({"do": "set", "name": "Volume", "value": "25%"}, "chat")[0], "DONE: volume is now 25% (it was 40%; set it to that to go back).")
        self.assertEqual((self.cards[0][0]["what"], self.cards[0][0]["text"]), ("Set volume to 25%", "now: 40%"))
        self.assertIn("already 25%", S.tool({"do": "set", "name": "volume", "value": 25}, "chat")[0])
        self.assertTrue(S.tool({"do": "set", "name": "stuck", "value": "on"}, "chat")[0].startswith("NOT AS ASKED"))
        self.say = "deny"
        self.assertTrue(S.tool({"do": "set", "name": "volume", "value": 90}, "chat")[1])
        self.assertEqual(held["v"], 25)

    def test_only_the_lists(self):
        for a in ({"do": "set", "name": "firewall", "value": "off"}, {"do": "open", "name": "windowsdefender"}, {"do": "open", "name": "display&x"}, {"do": "set", "name": "volume", "value": 500}, {"do": "set", "name": "dark mode", "value": "maybe"},
                  {"do": "set", "name": "wallpaper", "value": r"C:\nope.png"}):
            self.assertTrue(S.tool(a, "chat")[1], a)
        self.assertFalse([p for p in S.PAGES.values() if any(w in p for w in ("defender", "update", "signin", "account", "privacy", "network", "vpn", "proxy", "recovery", "developers"))])


if __name__ == "__main__":
    unittest.main(verbosity=1)
