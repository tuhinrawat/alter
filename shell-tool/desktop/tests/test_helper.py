"""test_helper.py - checks Alter's desktop helper against a dummy window (never your own apps).

    python -I test_helper.py
Everything is event-driven (the dummy app and the helper say when they are ready); only processes started here are ended.
"""
import base64
import ctypes
import json
import os
import queue
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from ctypes import wintypes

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

    def test_every_change_is_read_back(self):
        c = self.controls()
        r = self.act(c["Customer name"], "set_text", text="Asha")["result"]
        self.assertEqual((r["as_asked"], r["now"]), (True, "Asha"))
        r = self.act(c["Code"], "set_text", text="abc")["result"]                    # the app changes it to capitals
        self.assertEqual((r["as_asked"], r["now"]), (False, "ABC"))
        self.assertEqual(self.act(c["Urgent"])["result"]["now"], "On")
        self.assertTrue(self.act(c["High priority"])["result"]["as_asked"])
        r = self.act(c["Ping"])["result"]                                            # nothing to read: never claimed as checked
        self.assertEqual((r["finished"], r["as_asked"], r["now"]), (True, None, None))

    def test_number(self):
        v = self.controls()["Volume"]
        self.assertEqual((v["value"], v["range"], v["actions"]), ("30", "0 to 100", ["set_number"]))
        self.assertEqual(self.act(v, "set_number", number=101)["code"], "range")
        r = self.act(v, "set_number", number=70)["result"]
        self.assertEqual((r["as_asked"], r["now"]), (True, "70"))
        self.assertTrue(self.act(self.controls()["Save"])["ok"])
        end = time.monotonic() + 10
        while not os.path.exists(self.state) and time.monotonic() < end:
            time.sleep(0.02)
        with open(self.state, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["volume"], 70)

    def test_choose(self):
        size = self.controls()["Size"]
        self.assertEqual((size["value"], size["actions"]), ("Small", ["choose"]))
        r = self.act(size, "choose", item="Huge")
        self.assertEqual(r["code"], "noitem")
        self.assertIn("Small; Medium; Large", r["error"])
        r = self.act(self.controls()["Size"], "choose", item="large")["result"]
        self.assertEqual((r["as_asked"] or r["now"]), "Large" if not r["as_asked"] else True)
        size = self.controls()["Size"]
        self.assertEqual((size["value"], size["state"]), ("Large", "closed"))

    def test_the_person_keeps_the_keyboard(self):
        """Whatever window is in front stays there: what the person types must not land in the app Alter works in."""
        u, seen, going = ctypes.windll.user32, [], threading.Event()
        u.GetForegroundWindow.restype = ctypes.c_void_p
        def watch():
            while not going.is_set():
                seen.append((time.monotonic(), u.GetForegroundWindow() == self.hwnd))
                time.sleep(0.002)
        self.assertNotEqual(u.GetForegroundWindow(), self.hwnd, "the test window started in front")
        self.assertTrue(u.GetForegroundWindow(), "no window is in front (locked screen?), so this proves nothing")
        t = threading.Thread(target=watch, daemon=True)
        t.start()
        worst = {}
        for name, action, kw in (("Customer name", "set_text", {"text": "x"}), ("Urgent", "press", {}), ("Ping", "press", {}), ("High priority", "press", {}),
                                 ("Volume", "set_number", {"number": 40}), ("Item 3", "press", {}), ("Size", "choose", {"item": "Large"}), ("Items", "scroll", {"dir": "down"})):
            c = self.controls()[name]
            seen.clear()
            r = self.act(c, action, **kw)
            self.assertTrue(r["ok"], r)
            answered = time.monotonic()
            time.sleep(0.4)                                           # nor may it come forward a moment later
            rows = list(seen)
            self.assertFalse([1 for at, front in rows if front and at > answered + 0.02], f"{action} {name} took the keyboard")
            front = [at for at, f in rows if f]
            worst[f"{action} {name}"] = round((front[-1] - front[0]) * 1000) if front else 0
        going.set()
        t.join()
        print("ms in front:", worst, flush=True)

    def test_a_minimized_window_is_read_and_put_back(self):
        user = ctypes.WinDLL("user32")
        user.GetForegroundWindow.restype = wintypes.HWND
        for op in ("show", "read", "look"):
            user.ShowWindow(wintypes.HWND(self.hwnd), 7)                                   # minimized, without giving the keyboard to it
            self.assertTrue(user.IsIconic(wintypes.HWND(self.hwnd)))
            self.ok(op, hwnd=self.hwnd)
            self.assertFalse(user.IsIconic(wintypes.HWND(self.hwnd)), op)
            self.assertNotEqual(user.GetForegroundWindow(), self.hwnd, op)
            self.assertIn("Customer name", [c["name"] for c in self.ok("read", hwnd=self.hwnd)["controls"]])
            self.assertEqual(self.ok("tuck")["tucked"], 1)
            self.assertTrue(user.IsIconic(wintypes.HWND(self.hwnd)), op)
        user.ShowWindow(wintypes.HWND(self.hwnd), 4)
        self.ok("read", hwnd=self.hwnd)
        self.assertEqual(self.ok("tuck")["tucked"], 0)                                    # it was open before, so it stays open

    def test_scroll(self):
        c = self.controls()
        self.assertNotIn("Item 60", c)
        self.assertEqual(self.act(c["Items"], "scroll", dir="up")["code"], "end")
        for _ in range(20):
            r = self.act(self.controls()["Items"], "scroll", dir="down")
            if not r["ok"]:
                break
        self.assertEqual(r["code"], "end")
        self.assertIn("Item 60", self.controls())

    def test_the_app_is_told_about_every_change(self):
        """A value that only looks changed is worthless: the app's own change events must fire, as they do for a person."""
        self.assertTrue(self.act(self.controls()["Customer name"], "set_text", text="A")["ok"])
        self.assertTrue(self.act(self.controls()["Volume"], "set_number", number=70)["ok"])
        for name in ("Urgent", "High priority", "Item 3"):
            self.assertTrue(self.act(self.controls()[name])["ok"])
        self.assertTrue(self.act(self.controls()["Size"], "choose", item="Large")["ok"])
        self.assertTrue(self.act(self.controls()["Save"])["ok"])
        end = time.monotonic() + 10
        while not os.path.exists(self.state) and time.monotonic() < end:
            time.sleep(0.02)
        with open(self.state, encoding="utf-8") as f:
            s = json.load(f)
        self.assertEqual((s["item"], s["size"], s["volume"]), ("Item 3", "Large", 70))
        self.assertEqual(s["told"], "name volume urgent high items size")

    def test_value_changed_by_the_person_is_kept(self):
        c = self.controls()
        self.assertTrue(self.act(c["Customer name"], "set_text", text="typed meanwhile")["ok"])
        self.assertEqual(self.act(c["Customer name"], "set_text", text="from the card")["code"], "changed")
        self.assertTrue(self.act(c["Urgent"])["ok"])
        self.assertEqual(self.act(c["Urgent"])["code"], "changed")                   # a second press would undo the first
        self.assertEqual(self.controls()["Customer name"]["value"], "typed meanwhile")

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

    def test_shape_notices_a_dialog_but_not_a_value(self):
        c = self.controls()
        self.assertTrue(self.act(c["Customer name"], "set_text", text="x")["ok"])
        self.assertTrue(self.act(c["Ping"])["ok"])
        self.assertTrue(self.ok("shape", hwnd=self.hwnd)["same"])
        self.assertTrue(self.act(c["Open dialog"])["ok"])
        end = time.monotonic() + 10
        while self.ok("shape", hwnd=self.hwnd)["same"]:
            self.assertLess(time.monotonic(), end)
        self.assertEqual(self.act(c["Save"])["code"], "disabled")                    # what is under a dialog cannot be pressed
        self.assertTrue(self.act(self.controls()["OK"])["ok"])

    def test_by_sight(self):
        png = base64.b64decode(self.ok("look", hwnd=self.hwnd)["png"])
        w, h = struct.unpack(">II", png[16:24])
        self.assertEqual((png[:8], struct.unpack(">II", base64.b64decode(self.ok("look", hwnd=self.hwnd, fx=.5, fy=.5)["png"])[16:24])), (b"\x89PNG\r\n\x1a\n", (520, 320)))
        r, c = wintypes.RECT(), wintypes.POINT(630 + 100, 20 + 80)                   # the middle of the drawn Green button
        u = ctypes.windll.user32
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        u.GetWindowRect(ctypes.c_void_p(self.hwnd), ctypes.byref(r))
        u.ClientToScreen(ctypes.c_void_p(self.hwnd), ctypes.byref(c))
        at = {"fx": (c.x - r.left) / w, "fy": (c.y - r.top) / h}
        spot = self.ok("spot", hwnd=self.hwnd, **at)
        self.assertFalse(spot["field"])
        say = {k: spot[k] for k in ("role", "name", "title")}
        self.assertEqual(self.ask("click_at", hwnd=self.hwnd, **at, **{**say, "name": "other"})["code"], "changed")
        u.GetForegroundWindow.restype = ctypes.c_void_p
        before = u.GetForegroundWindow()
        self.ok("click_at", hwnd=self.hwnd, **at, **say)
        end = time.monotonic() + 5
        while base64.b64decode(self.ok("look", hwnd=self.hwnd)["png"]) == png:
            self.assertLess(time.monotonic(), end, "the click did not arrive")
        self.assertTrue(u.GetForegroundWindow() != self.hwnd or before == self.hwnd, "the click took the keyboard")
        self.act(self.controls()["Save"])
        while not os.path.exists(self.state):
            self.assertLess(time.monotonic(), end + 5)
            time.sleep(0.02)
        with open(self.state, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["drawn"], "Green")
        self.assertEqual(self.ask("look", hwnd=self.hwnd, fx=1.5, fy=0)["code"], "bad")

    def test_only_listed_apps_start(self):
        apps = self.ok("apps")["apps"]
        self.assertIn("Calculator", apps)
        for bad in ("Command Prompt", "Windows PowerShell", "Terminal", "Settings", "Registry Editor", "Google Chrome", "Microsoft Edge", "Microsoft Store", "Claude", "Run",
                    "Tailscale", "File Explorer", "Control Panel", "C:\\Windows\\System32\\cmd.exe", "calc.exe", "shell:AppsFolder", ""):
            self.assertNotIn(bad, apps)
            self.assertEqual(self.ask("launch", name=bad)["code"], "noapp", bad)
        self.assertEqual([a for a in apps if "uninstall" in a.lower() or "partition" in a.lower()], [])

    def test_picture(self):
        p = os.path.join(self.tmp.name, "shot.png")
        r = self.ok("shot", hwnd=self.hwnd, path=p)
        self.assertGreater(r["width"], 300)
        with open(p, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


class PageAppTest(unittest.TestCase):
    """An app around a web page that answers late: 1.2 s until a press shows, then an empty list that fills 0.3 s later."""
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
        from desktop import desktop as D
        cls.D, cls.tmp = D, tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        exe = os.path.join(cls.tmp.name, "AlterPageTest.exe")
        b = subprocess.run([*PS, "-File", os.path.join(HERE, "build_pageapp.ps1"), "-Out", exe], capture_output=True, text=True, timeout=90, creationflags=NOWIN)
        if b.returncode == 3:
            raise unittest.SkipTest("no signed WebView2 files on this PC")
        if b.returncode:
            raise RuntimeError(b.stdout + b.stderr)
        cls.app = Lines([exe, os.path.join(cls.tmp.name, "data")])
        cls.addClassCleanup(cls.app.end)
        cls.hwnd, cls.helper = int(cls.app.line(30).split()[1]), D.Helper()
        if hasattr(cls.helper, "close"):
            cls.addClassCleanup(cls.helper.close)
        until = time.monotonic() + 10
        while time.monotonic() < until and not cls.find("Unread"):
            time.sleep(.1)

    @classmethod
    def find(cls, name):
        return next((c for c in cls.helper.ask("read", hwnd=cls.hwnd)["controls"] if c["name"] == name and c["role"] == "Button"), None)

    def press(self, name):
        c = self.find(name)
        return self.helper.ask("act", ref=c["ref"], action="press", role=c["role"], name=c["name"])

    def test_a_late_answer_is_waited_for(self):
        for want, rows in (("On", 3), ("Off", 12)):
            before = self.helper.ask("read", hwnd=self.hwnd)
            self.assertTrue(before["page"])
            r = self.press("Unread")
            self.assertEqual((r["now"], r["as_asked"]), (want, True))
            view = self.D.settle(self.helper, self.hwnd, before, True)
            self.assertEqual(len({c["name"] for c in view["controls"] if c["role"] == "DataItem" and "chat " in c["name"].lower()}), rows)      # not the empty list in between
        self.assertNotEqual(ctypes.WinDLL("user32").GetForegroundWindow(), self.hwnd)

    def test_a_blank_picture_is_not_taken_for_the_app(self):
        self.assertFalse(self.helper.ask("look", hwnd=self.hwnd)["blank"])
        path = os.path.join(self.tmp.name, "shot.png")

        def size():                                                                                                                # "shot" does not wait, and one colour makes a small file
            self.helper.ask("shot", hwnd=self.hwnd, path=path)
            return os.path.getsize(path)
        drawn = size()
        self.press("Go dark")
        until = time.monotonic() + 5
        while (now := size()) > drawn / 2 and time.monotonic() < until:
            time.sleep(.01)
        self.assertLess(now, drawn / 2, "the dummy did not go dark")
        t = time.monotonic()
        self.assertFalse(self.helper.ask("look", hwnd=self.hwnd)["blank"])                                                          # waited until it was drawn again
        self.assertGreater(time.monotonic() - t, .3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
