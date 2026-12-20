"""test_helper.py - checks Alter's desktop helper against a dummy window (never your own apps).

    python -I test_helper.py
Everything is event-driven (the dummy app and the helper say when they are ready); only processes started here are ended.
"""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(os.path.dirname(HERE), "helper.ps1")
NOWIN = subprocess.CREATE_NO_WINDOW
PS = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
sys.stdout.reconfigure(encoding="utf-8")


class Lines:
    """A process's stdout as lines with a deadline."""
    def __init__(self, args, **kw):
        self.p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", creationflags=NOWIN, **kw)
        self.q, self.err = queue.Queue(), []
        threading.Thread(target=lambda: [self.q.put(x) for x in self.p.stdout] + [self.q.put(None)], daemon=True).start()
        threading.Thread(target=lambda: self.err.extend(self.p.stderr), daemon=True).start()

    def line(self, secs):
        x = self.q.get(timeout=secs)
        if x is None:
            self.p.wait(5)
            raise RuntimeError(f"ended early ({self.p.returncode}): {''.join(self.err)[-1500:]}")
        return x.strip()

    def end(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait(10)


class HelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.exe = os.path.join(cls.tmp.name, "AlterDesktopTest.exe")
        cls.helper = Lines([*PS, "-MTA", "-File", HELPER], stdin=subprocess.PIPE)          # compiles while the test app builds
        b = subprocess.run([*PS, "-File", os.path.join(HERE, "build_testapp.ps1"), "-Out", cls.exe], capture_output=True, text=True,
                           timeout=90, creationflags=NOWIN)
        if b.returncode:
            cls.helper.end()
            raise RuntimeError(b.stdout + b.stderr)
        assert json.loads(cls.helper.line(90)) == {"ready": True}
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.helper.end()
        cls.tmp.cleanup()

    def setUp(self):
        self.state = os.path.join(self.tmp.name, self.id().split(".")[-1] + ".json")
        self.app = Lines([self.exe, self.state])
        self.addCleanup(self.app.end)
        self.hwnd = int(self.app.line(20).split()[1])

    def ask(self, op, **kw):
        type(self).n += 1
        self.helper.p.stdin.write(json.dumps({"id": self.n, "op": op, **kw}) + "\n")
        self.helper.p.stdin.flush()
        r = json.loads(self.helper.line(30))
        self.assertEqual(r["id"], self.n)
        return r

    def ok(self, op, **kw):
        r = self.ask(op, **kw)
        self.assertTrue(r["ok"], r)
        return r["result"]

    def controls(self):
        return {c["name"]: c for c in self.ok("read", hwnd=self.hwnd)["controls"] if c["actions"] or c["value"]}

    def act(self, c, action="press", **kw):
        return self.ask("act", ref=c["ref"], action=action, role=c["role"], name=c["name"], **kw)

    def test_full_form(self):
        c = self.controls()
        text = 'Zoë "₹1,250" \\ 東京'
        self.assertTrue(self.act(c["Customer name"], "set_text", text=text)["ok"])
        for name in ("Urgent", "High priority", "Save"):
            r = self.act(c[name])
            self.assertTrue(r["ok"], r)
        end = time.monotonic() + 10
        while not os.path.exists(self.state) and time.monotonic() < end:
            time.sleep(0.02)
        with open(self.state, encoding="utf-8") as f:
            s = json.load(f)
        self.assertEqual((s["name"], s["urgent"], s["high"], s["saves"]), (text, True, True, 1))
        self.assertEqual(self.controls()["Customer name"]["value"], text)

    def test_password_is_hidden_and_never_filled(self):
        raw = self.ask("read", hwnd=self.hwnd)
        self.assertNotIn("hunter2", json.dumps(raw))
        pw = next(c for c in raw["result"]["controls"] if c["name"] == "Password")
        self.assertNotIn("set_text", pw["actions"])
        self.assertEqual(self.act(pw, "set_text", text="x")["code"], "password")

    def test_changed_control_is_refused(self):
        c = self.controls()
        self.assertTrue(self.act(c["Swap me"])["ok"])                 # Save now says "Delete everything"
        self.assertEqual(self.act(c["Save"])["code"], "changed")
        self.assertFalse(os.path.exists(self.state))

    def test_stale_disabled_and_closed(self):
        c = self.controls()
        self.assertEqual(self.act(c["Disabled"])["code"] if "Disabled" in c else "disabled", "disabled")
        self.controls()
        self.assertEqual(self.act(c["Save"])["code"], "stale")
        self.app.end()
        self.assertEqual(self.ask("read", hwnd=self.hwnd)["code"], "gone")

    def test_modal_dialog_does_not_hang(self):
        c = self.controls()
        t = time.monotonic()
        r = self.act(c["Open dialog"])
        self.assertTrue(r["ok"], r)
        self.assertLess(time.monotonic() - t, 8)
        end = time.monotonic() + 10                                   # the dialog's own button is seen, and closes it
        while "OK" not in (now := self.controls()):
            self.assertLess(time.monotonic(), end)
        self.assertTrue(self.act(now["OK"])["ok"])
        while "OK" in self.controls():
            self.assertLess(time.monotonic(), end)

    def test_document_switch_voids_the_approval(self):
        c = self.controls()
        self.assertTrue(self.act(c["Other document"])["ok"])          # the person moved on while the card was waiting
        for name, action, kw in (("Customer name", "set_text", {"text": "x"}), ("Save", "press", {})):
            self.assertEqual(self.act(c[name], action, **kw)["code"], "changed")
        self.assertEqual(self.controls()["Customer name"]["value"], "")

    def test_blocked_apps(self):
        wins = self.ok("windows")["windows"]
        mine = next(w for w in wins if w["hwnd"] == self.hwnd)
        self.assertFalse(mine["blocked"])
        shell = [w for w in wins if w["blocked"]]
        self.assertTrue(shell, "expected at least the Windows shell")
        for w in shell:
            self.assertEqual(w["title"], "")
            self.assertEqual(self.ask("read", hwnd=w["hwnd"])["code"], "blocked")
            self.assertEqual(self.ask("shot", hwnd=w["hwnd"], path=os.path.join(self.tmp.name, "no.png"))["code"], "blocked")

    def test_picture(self):
        p = os.path.join(self.tmp.name, "shot.png")
        r = self.ok("shot", hwnd=self.hwnd, path=p)
        self.assertGreater(r["width"], 300)
        with open(p, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
