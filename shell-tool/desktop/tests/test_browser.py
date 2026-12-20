"""test_browser.py - Alter's browser against a small site served here: what it reads, what it refuses. Invisible window, throwaway
profile: no sign-ins are touched, nothing on the internet is opened, no model is used.

    python -I test_browser.py
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import browser as B      # noqa: E402

HOME = """<!doctype html><title>Shop</title><h1>My shop</h1><p>The price is 30</p><div style="display:none">HIDDEN TRAP</div>
<a href="/two">Second page</a> <button id=b onclick="document.title='pressed'">Press me</button> <button disabled>Not now</button>
<label>Your name <input id=n></label> <label>Password <input type=password value=hunter2></label> <label>Code <input autocomplete=one-time-code></label>
<label>Card number <input name=card></label> <button onclick="document.title = confirm('Pay now?') ? 'PAID' : 'not paid'">Pay</button>"""
PAGES = {
    "/": HOME,
    "/two": "<!doctype html><title>Two</title><h1>Second</h1>",
    "/script": "<!doctype html><title>waiting</title><script>fetch('http://127.0.0.1:8092/health', {mode: 'no-cors'}).then(() => document.title = 'REACHED', () => document.title = 'blocked')</script>",
    "/frame": "<!doctype html><title>Frame</title><h1>Outer</h1><iframe src='http://127.0.0.1:8092/health'></iframe>",
    "/login": "<!doctype html><title>Sign in</title><form method=post action=/two onsubmit=\"event.preventDefault(); document.title = user.value + '/' + (pw.value === 'the secret' ? 'right' : 'wrong')\">"
              "<label>Email <input id=user type=email></label><label>Password <input id=pw type=password></label><button>Sign in</button></form>",
    "/cookie": "<!doctype html><title>c</title><script>document.cookie = 'session=1; max-age=9999'; document.title = document.cookie</script>",
    "/session": "<!doctype html><title>s</title><script>document.cookie = 'only=this-session'; document.title = document.cookie</script>",
    "/cookie-left": "<!doctype html><title>c</title><script>document.title = document.cookie || 'none'</script>",
    "/canvas": "<!doctype html><title>Chart</title><body style='margin:0'><canvas id=c width=400 height=300></canvas><button style='position:absolute;left:500px;top:100px;width:100px;height:40px'>Buy now</button><div style='height:3000px'></div>"
               "<script>c.onclick = (e) => { document.title = 'at ' + e.offsetX + ',' + e.offsetY }</script>",
    "/file": None,
}


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:8092/health")
            self.end_headers()
            return
        page = PAGES.get(self.path)
        self.send_response(200 if self.path in PAGES else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8" if page else "application/octet-stream")
        if self.path == "/file":
            self.send_header("Content-Disposition", "attachment; filename=x.exe")
        self.end_headers()
        self.wfile.write((page or "data").encode())

    def log_message(self, *_):
        pass


class AddressTest(unittest.TestCase):
    def test_addresses(self):
        for bad in ("file:///C:/Windows/win.ini", "chrome://settings", "javascript:1", "ftp://example.com/", "http://127.0.0.1:8092/", "http://localhost:8080/", "http://[::1]:8092/",
                    "http://127.1:8092/", "http://2130706433:8092/", "http://192.168.1.1/", "http://10.0.0.5/", "http://169.254.169.254/", "https://user:pass@example.com/", "http:///x", "about:blank"):
            with self.assertRaises(B.BrowserError, msg=bad):
                B.allowed_url(bad)
        self.assertEqual(B.allowed_url("http://localhost:3000/a", [("localhost", 3000)]), "localhost")
        with self.assertRaises(B.BrowserError):                       # Alter's own pages stay shut, even when somebody added them
            B.allowed_url("http://127.0.0.1:8092/", [("127.0.0.1", 8092)])


class TabsTest(unittest.TestCase):
    def test_tabs_do_not_pile_up_and_the_sign_in_stays(self):
        site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        port = site.server_address[1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            def start():
                return B.Browser(local=[("127.0.0.1", port)], profile=tmp, headless=True)
            b = start()
            try:
                b.open(f"http://127.0.0.1:{port}/session")
                for _ in range(4):
                    b.call("Target.createTarget", url=f"http://127.0.0.1:{port}/two")
                self.assertEqual(len(b.tabs()), 5)
                b.tidy = lambda: None                                   # left behind, as by the person's sign-in window
            finally:
                b.close()
            real, found = B.Browser.tidy, []
            B.Browser.tidy = lambda me: (found.append(len(me.tabs())), real(me))[1]
            self.addCleanup(lambda: setattr(B.Browser, "tidy", real))
            for _ in range(3):
                b = start()
                try:
                    end = time.monotonic() + 5
                    while len(b.tabs()) > 1 and time.monotonic() < end:
                        time.sleep(.05)
                    self.assertEqual(b.tabs(), [b.target])
                    b.open(f"http://127.0.0.1:{port}/cookie-left")
                    self.assertIn("only=this-session", b.read()["title"])                # a sign-in that lasts for a session is still there
                finally:
                    b.close()
            self.assertGreater(found[0], 4, "the old tabs did not come back, so this proves nothing")
            self.assertLessEqual(max(found[1:]), 3, found)


class MinimizedTest(unittest.TestCase):
    def test_works_without_coming_to_the_front(self):
        import ctypes
        from ctypes import wintypes as wt
        user = ctypes.WinDLL("user32")
        user.GetForegroundWindow.restype = wt.HWND
        site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        base, local = f"http://127.0.0.1:{site.server_address[1]}", [("127.0.0.1", site.server_address[1])]
        front, over = set(), threading.Event()

        def look():
            while not over.is_set():
                pid = wt.DWORD()
                user.GetWindowThreadProcessId(wt.HWND(user.GetForegroundWindow() or 0), ctypes.byref(pid))
                front.add(pid.value)
                time.sleep(.005)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            b = B.Browser(local=local, profile=tmp, headless=True)
            try:
                b.open(base + "/session")
            finally:
                b.close()
            threading.Thread(target=look, daemon=True).start()
            self.addCleanup(over.set)
            for _ in range(2):
                b = B.Browser(local=local, profile=tmp, minimized=True)
                try:
                    windows, kind = [], ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
                    b.open(base + "/cookie-left")
                    self.assertIn("only=this-session", b.read()["title"])                    # a sign-in that lasts for a session is there too

                    def see(h, _):
                        pid, name = wt.DWORD(), ctypes.create_unicode_buffer(64)
                        user.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
                        user.GetClassNameW(wt.HWND(h), name, 64)
                        if pid.value == b.p.pid and name.value == "Chrome_WidgetWin_1" and user.IsWindowVisible(wt.HWND(h)):
                            windows.append(bool(user.IsIconic(wt.HWND(h))))
                        return True
                    user.EnumWindows(kind(see), 0)
                    self.assertTrue(all(windows), windows)
                    self.assertEqual(b.tabs(), [b.target])
                    self.assertNotIn(b.p.pid, front)
                finally:
                    b.close()


class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.port = cls.site.server_address[1]
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        try:
            cls.b = B.Browser(local=[("127.0.0.1", cls.port)], profile=cls.tmp.name, headless=True)
        except BaseException:
            cls.site.shutdown()
            cls.site.server_close()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.site.shutdown()
        cls.site.server_close()
        cls.tmp.cleanup()

    def go(self, path):
        self.b.open(f"http://127.0.0.1:{self.port}{path}")
        return self.b.read()

    def line(self, page, name):
        return next(x for x in page["lines"] if x["name"] == name and x["ref"])

    def title(self, *wanted):
        end = time.monotonic() + 10
        while (t := self.b.read()["title"]) not in wanted and time.monotonic() < end:
            time.sleep(0.02)
        return t

    def test_reads_what_is_shown(self):
        page = self.go("/")
        text = json.dumps(page)
        for want in ("My shop", "The price is 30", "Second page", "Press me"):
            self.assertIn(want, text)
        self.assertNotIn("HIDDEN TRAP", text)
        self.assertNotIn("hunter2", text)
        self.assertEqual(next(x for x in page["lines"] if x["name"] == "Not now")["can"], [])

    def test_click_link_and_button(self):
        x = self.line(self.go("/"), "Second page")
        self.assertTrue(self.b.about(x["ref"], x["role"], x["name"])["href"].endswith("/two"))
        self.b.click(x["ref"], x["role"], x["name"])
        self.assertEqual(self.b.read()["title"], "Two")
        x = self.line(self.go("/"), "Press me")
        self.b.click(x["ref"], x["role"], x["name"])
        self.assertEqual(self.title("pressed"), "pressed")

    def test_only_the_approved_control(self):
        x = self.line(self.go("/"), "Press me")
        self.b.page("Runtime.evaluate", expression="document.getElementById('b').textContent = 'Delete all'")
        with self.assertRaises(B.BrowserError) as e:
            self.b.click(x["ref"], x["role"], x["name"])
        self.assertEqual(e.exception.code, "changed")
        self.b.read()
        with self.assertRaises(B.BrowserError) as e:
            self.b.click(x["ref"], x["role"], x["name"])
        self.assertEqual(e.exception.code, "stale")

    def test_typing(self):
        page = self.go("/")
        x = self.line(page, "Your name")
        self.assertTrue(self.b.type(x["ref"], x["role"], x["name"], 'Zoë "₹1,250"'))
        for name in ("Password", "Code", "Card number"):
            x = self.line(page, name)
            with self.assertRaises(B.BrowserError, msg=name) as e:
                self.b.type(x["ref"], x["role"], x["name"], "1234")
            self.assertEqual(e.exception.code, "private", name)

    def test_a_question_from_the_page_is_never_accepted(self):
        x = self.line(self.go("/"), "Pay")
        self.b.click(x["ref"], x["role"], x["name"])
        self.assertEqual(self.title("PAID", "not paid"), "not paid")
        self.assertEqual(self.b.read()["dialog"], "Pay now?")

    def test_pages_cannot_reach_alter(self):
        with self.assertRaises(B.BrowserError):                       # a redirect
            self.go("/away")
        self.go("/script")
        self.assertEqual(self.title("REACHED", "blocked"), "blocked")
        self.assertNotIn('"ok"', json.dumps(self.go("/frame")))

    def test_no_downloads(self):
        before = set(os.listdir(os.path.expanduser("~/Downloads")))
        try:
            self.go("/file")
        except B.BrowserError:
            pass
        self.assertEqual([x for x in set(os.listdir(os.path.expanduser("~/Downloads"))) - before if x.startswith("x")], [])

    def test_saved_password_goes_to_the_page_only(self):
        self.go("/login")
        asked = []
        what = self.b.fill_login(lambda url: asked.append(url) or ("me@example.com", "the secret"))
        self.assertEqual((what, asked), ("user name and password", [f"http://127.0.0.1:{self.port}/login"]))
        self.assertNotIn("the secret", json.dumps(self.b.read()))
        self.b.enter()
        self.assertEqual(self.title("me@example.com/right", "me@example.com/wrong"), "me@example.com/right")
        self.go("/two")
        with self.assertRaises(B.BrowserError) as e:
            self.b.fill_login(lambda url: ("me", "the secret"))
        self.assertNotIn("the secret", str(e.exception))

    def test_by_sight(self):
        self.go("/canvas")
        w, h = self.b.size()
        self.assertEqual([self.b.shot()[:8], self.b.shot((.5, .5))[:8]], [b"\x89PNG\r\n\x1a\n"] * 2)
        spot = self.b.at(100 / w, 50 / h)
        self.assertEqual((spot["tag"], spot["control"], spot["role"]), ("canvas", False, "picture"))
        self.b.click_at(100 / w, 50 / h, spot)
        self.assertEqual(self.title("at 100,50"), "at 100,50")
        real = self.b.at(550 / w, 120 / h)
        self.assertEqual((real["control"], real["name"], real["role"]), (True, "Buy now", "button"))
        with self.assertRaises(B.BrowserError):                       # something else is there now
            self.b.click_at(550 / w, 120 / h, spot)
        self.assertTrue(self.b.scroll("down"))
        self.b.read()
        self.assertEqual([(x["id"], x["what"], x["size"]) for x in self.b.drawings], [("d1", "drawing", "400 x 300")])
        self.b.scroll("down")
        png, (x, y, fw, fh) = self.b.drawing(0)                       # out of sight: brought back, whole, enlarged
        self.assertGreater(int.from_bytes(png[16:20], "big"), 700)
        self.assertEqual(self.b.at(x + fw / 2, y + fh / 2)["tag"], "canvas")
        self.assertIn(False, (self.b.scroll("down") for _ in range(40)), "never reached the end")

    def test_forget_signs_out(self):
        self.assertEqual(self.go("/cookie")["title"], "session=1")
        self.assertEqual(self.b.forget(["example.com"]), 0)
        self.assertEqual(self.b.forget(["127.0.0.1"]), 1)
        self.assertEqual(self.go("/cookie-left")["title"], "none")

    def test_picture(self):
        self.go("/")
        p = os.path.join(self.tmp.name, "page.png")
        self.b.picture(p)
        with open(p, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
