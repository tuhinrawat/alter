"""test_pages.py - pages Qwen makes: shown, served safely, noticed when a command makes them. No model, no browser.

    python -I test_pages.py
"""
import http.client
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [SHELL, os.path.dirname(SHELL)]
os.environ["ALTER_PAGES_PORT"] = "0"
import pages as P      # noqa: E402

HTML = "<!doctype html><link rel=stylesheet href=a.css><h1>Hi</h1>"


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = P.serve()
        P.PORT = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = os.path.join(t.name, "site")
        os.makedirs(self.dir)
        P.DIR = os.path.join(t.name, "designs")
        P.shown.clear()
        for name, text in (("a.html", HTML), ("a.css", "h1{}"), ("other.html", "private"), ("notes.txt", "private"), ("data.json", "{}"), ("../secret.css", "private")):
            with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
                f.write(text)

    def get(self, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", P.PORT, timeout=10)
        c.request("GET", path, headers={"Host": host or f"127.0.0.1:{P.PORT}"})
        r = c.getresponse()
        out = r.status, r.read().decode(), dict(r.getheaders())
        c.close()
        return out

    def test_make_show_and_change(self):
        text, failed = P.tool({"title": "Chat App", "html": HTML, "device": "phone"})
        self.assertFalse(failed, text)
        (p,) = P.listing()
        self.assertEqual((p["title"], p["device"], os.path.basename(p["path"])), ("Chat App", "phone", "chat-app.html"))
        status, body, head = self.get(p["url"].split(str(P.PORT), 1)[1])
        self.assertEqual((status, body), (200, HTML))
        self.assertIn("connect-src 'self'", head["Content-Security-Policy"])
        P.tool({"title": "Chat App", "html": HTML + "2"})                                  # the same page, new version; the old one is kept
        (q,) = P.listing()
        self.assertEqual((q["url"], self.get(q["url"].split(str(P.PORT), 1)[1])[1]), (p["url"], HTML + "2"))
        self.assertGreater(q["at"], p["at"])
        self.assertEqual(sorted(os.listdir(P.DIR)), ["chat-app.html", "chat-app.v1.html"])

    def test_browser_review_is_scoped_to_new_chat_mockups(self):
        args = {"title": "Picker", "html": HTML, "review": True,
                "review_action": {"button": "Open project", "expected_text": "Opened Research"}}
        with patch("mockup_browser.installed_review", return_value="Browser review unavailable.") as review:
            text, failed = P.tool(args)
            self.assertFalse(failed, text)
            self.assertIn("Browser review unavailable.", text)
            review.assert_called_once_with(HTML, args["review_action"])
            P.tool(args, by="code")
            P.tool({"title": "Existing", "path": os.path.join(self.dir, "a.html"), "review": True})
            review.assert_called_once()
        self.assertTrue(os.path.isfile(os.path.join(P.DIR, "picker.html")))

    def test_a_page_from_a_private_chat_gets_nothing_from_the_web(self):
        for private, web in ((False, True), (True, False)):
            P.shown.clear()
            P.tool({"title": "x", "html": HTML}, private=private)
            csp = self.get(P.listing()[0]["url"].split(str(P.PORT), 1)[1])[2]["Content-Security-Policy"].split(";")[0]
            self.assertEqual("https:" in csp, web)
        P.tool({"title": "x", "html": HTML}, private=False)           # once private, the same page stays so
        self.assertNotIn("https:", self.get(P.listing()[0]["url"].split(str(P.PORT), 1)[1])[2]["Content-Security-Policy"].split(";")[0])

    def test_bad_calls(self):
        for a in ({}, {"title": "x"}, {"title": "x", "html": "just text"}, {"title": "x", "path": os.path.join(self.dir, "notes.txt")}, {"title": "x", "path": "C:\\no\\such.html"}):
            self.assertTrue(P.tool(a)[1], a)
        self.assertEqual(P.listing(), [])

    def test_only_this_page_and_its_parts_are_served(self):
        e = P.show(os.path.join(self.dir, "a.html"))
        self.assertEqual([self.get(f"/{e['id']}/{x}")[0] for x in ("a.html", "a.css")], [200, 200])
        for x in ("other.html", "notes.txt", "data.json", "../secret.css", "..%2fsecret.css", "%2e%2e/secret.css", "..%5csecret.css", "C:/Windows/win.ini", ""):
            self.assertEqual(self.get(f"/{e['id']}/{x}")[0], 404, x)
        for x in ("/", "/a.html", "/wrong/a.html", f"/{e['id'][:-1]}/a.html"):
            self.assertEqual(self.get(x)[0], 404, x)
        self.assertEqual(self.get(f"/{e['id']}/a.html", host="evil.test")[0], 403)

    def test_noticed(self):
        a, old = os.path.join(self.dir, "a.html"), os.path.join(self.dir, "other.html")
        os.utime(old, (1, 1))
        now = time.time()
        self.assertEqual(P.noticed(f"Set-Content '{old}'", now), [])                       # only mentioned, not made
        self.assertEqual(P.noticed(f"$h | Set-Content -Path '{a}'", now - 5), [a])
        P.shown.clear()
        self.assertEqual(P.noticed(f"Start-Process '{old}'", now), [old])                  # the person was meant to see it
        self.assertEqual([p["path"] for p in P.listing()], [os.path.realpath(old)])
        self.assertEqual(P.noticed("no pages here C:\\x\\y.txt", now), [])

    def test_phone_is_recognised(self):
        p = os.path.join(self.dir, "a.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write("<style>.phone{width: 390px}</style>")
        self.assertEqual((P.guess(p), P.guess(os.path.join(self.dir, "other.html"))), ("phone", "desktop"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
