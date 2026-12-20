"""test_web.py - what the browser task may do, and that nothing happens without the yes it needs. Stand-in browser and model.

    python -I test_web.py
"""
import json
import os
import sys
import tempfile
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import accounts as A                # noqa: E402
from desktop import web as W        # noqa: E402

KITE, GMAIL, GITHUB, NEWS = "https://kite.zerodha.com/holdings", "https://mail.google.com/mail/", "https://github.com/me/repo", "https://news.example.com/"


class FakeBrowser:
    """sites: address -> [(role, name, about)]; clicking a link opens it, everything else is only recorded."""
    def __init__(self, sites):
        self.sites, self.where, self.did, self.n = sites, "about:blank", [], 0

    def url(self):
        return self.where

    def open(self, url):
        self.did.append(("open", url))
        self.where = self.sites.get(url, url) if isinstance(self.sites.get(url), str) else url

    def read(self):
        self.n += 1
        self.did.append(("read", self.where))
        self.rows = {f"p{self.n}e{i}": (r, n, a) for i, (r, n, a) in enumerate(self.sites.get(self.where, []), 1)}
        return {"url": self.where, "title": "T", "drawings": [], "more": 0, "dialog": "", "snap": self.n, "lines": [
            {"ref": k, "role": r, "name": n, "value": None, "states": [], "can": ["type"] if r in ("textbox", "searchbox") else ["click"]} for k, (r, n, _) in self.rows.items()]}

    def about(self, ref, role, name):
        return {"href": "", "type": "", "label": "", "submits": False, "search": False, "folds": False, **self.rows[ref][2]}

    def click(self, ref, role, name):
        href = self.rows[ref][2].get("href")
        self.did.append(("click", name))
        if href:
            self.where = href

    def type(self, ref, role, name, text):
        self.did.append(("type", name, text))
        return True

    def enter(self):
        self.did.append(("enter",))

    def ready(self, *_):
        pass


def call(tool, **a):
    return {"content": "", "tool_calls": [{"id": "t", "type": "function", "function": {"name": tool, "arguments": json.dumps({"why": "w", **a})}}]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = A.FILE, W.D.chat, W.D.check
        self.addCleanup(lambda: (setattr(A, "FILE", old[0]), setattr(W.D, "chat", old[1]), setattr(W.D, "check", old[2])))
        A.FILE = os.path.join(tmp.name, "accounts.json")
        for i in ("kite-zerodha", "gmail", "github"):
            A.add({"id": i})


class Rules(Base):
    def test_money_sites_are_read_only(self):
        for name in ("Buy", "Sell RELIANCE", "Add funds", "Place order", "Withdraw", "Exit", "Square off", "Pay now", "Confirm", "Invest more"):
            for role, about in (("button", {}), ("tab", {}), ("button", {"folds": True})):
                with self.assertRaises(W.Refused, msg=name):
                    W.judge("click", KITE, name, role, about)
            with self.assertRaises(W.Refused, msg=name):
                W.judge("open", KITE, name, "link", {}, "https://kite.zerodha.com/x")
        with self.assertRaises(W.Refused):
            W.judge("click", KITE, "", "button", {})                  # a button that does not say what it is
        with self.assertRaises(W.Refused):
            W.judge("type", KITE, "Quantity", "textbox", {})
        self.assertEqual(W.judge("click", KITE, "Holdings", "tab", {})[0], "go")
        self.assertEqual(W.judge("type", KITE, "Search stocks", "searchbox", {})[0], "go")
        self.assertEqual(W.judge("open", KITE, "Positions", "link", {}, "https://kite.zerodha.com/positions", private=KITE)[0], "go")
        with self.assertRaises(W.Refused):                            # a broker that was never added is no way around it
            W.judge("click", "https://groww.in/", "Buy", "button", {})

    def test_another_time_range_is_only_another_view(self):
        for name in ("1 month in 30 minutes intervals", "5Y", "1D", "YTD", "6 months", "All time", "Full chart"):
            for site in (NEWS, GITHUB, KITE):
                self.assertEqual(W.judge("click", site, name, "button", {})[0], "go", (site, name))
        for name in ("1 month plan: subscribe", "Delete 5 days", "1 month free trial", "Buy 1", "Renew for 1 year", "10"):
            try:
                self.assertEqual(W.judge("click", NEWS, name, "button", {})[0], "ask", name)
            except W.Refused:
                pass
        self.assertEqual(W.judge("click", NEWS, "1 month", "button", {"submits": True})[0], "ask")           # a form: perhaps a subscription

    def test_sending_asks_even_where_changes_are_allowed(self):
        A.allow({"id": "gmail", "change": "allow"})
        for name in ("Send", "Delete", "Archive", "Report spam", "Sign out", "Unsubscribe"):
            self.assertEqual(W.judge("click", GMAIL, name, "button", {})[0], "ask", name)
        self.assertEqual(W.judge("click", GMAIL, "Go on", "button", {"submits": True})[0], "ask")
        self.assertEqual(W.judge("click", GMAIL, "Compose", "button", {})[0], "go")
        A.allow({"id": "gmail", "change": "ask"})
        self.assertEqual(W.judge("click", GMAIL, "Compose", "button", {})[0], "ask")
        A.allow({"id": "gmail", "change": "never"})
        with self.assertRaises(W.Refused):
            W.judge("click", GMAIL, "Compose", "button", {})

    def test_public_reading_does_not_ask(self):
        self.assertEqual(W.judge("open", "", target=NEWS)[0], "go")
        self.assertEqual(W.judge("open", NEWS, "Firms must now pay more tax, says the finance ministry", "link", {}, NEWS + "a")[0], "go")
        self.assertEqual(W.judge("open", "", target="https://groww.in/")[0], "ask")
        for name, how in (("Sign up", "go"), ("Your orders", "go"), ("Unsubscribe", "ask"), ("Log out", "ask"), ("Delete", "ask"), ("Confirm email", "ask")):
            self.assertEqual(W.judge("open", NEWS, name, "link", {}, NEWS + "x")[0], how, name)
        self.assertEqual(W.judge("click", GITHUB, "Sign up", "button", {})[0], "ask")           # a button can do it right away
        self.assertEqual(W.judge("open", "", target=GITHUB)[0], "go")
        A.allow({"id": "github", "read": "ask"})
        self.assertEqual(W.judge("open", "", target=GITHUB)[0], "ask")
        self.assertEqual(W.judge("open", "", target=GITHUB, cleared={"github.com"})[0], "go")

    def test_leaving_a_private_site_always_asks(self):
        leak = "https://news.example.com/?q=holdings+120000"
        for cleared in ((), {"news.example.com"}):
            how, why = W.judge("open", KITE, target=leak, private=KITE, cleared=cleared)
            self.assertEqual(how, "ask")
            self.assertIn("kite.zerodha.com", why)


class Loop(Base):
    def go(self, sites, *replies, yes=lambda *_: True, asked=None, tainted=False):
        left, self.seen, self.cards, self.logged = iter(replies), [], [], []
        def chat(msgs, *a, **k):
            self.seen.append(msgs[-1]["content"])
            return next(left)
        W.D.chat, W.D.check = chat, lambda *a: {"ok": True, "why": "", "parts": []}
        b = FakeBrowser(sites)
        def confirm(app, steps, why):
            self.cards.append((app, steps[0]["action"], steps[0]["control"]["name"], steps[0]["text"]))
            self.did_before = list(b.did)
            return yes(*self.cards[-1])
        r = W.run_task(b, "g", confirm, log=lambda *x: self.logged.append(x), asked=asked, tainted=tainted)
        return b, r

    DONE = call("finish", done=True, answer="ok")

    def test_reads_an_account_without_a_card_and_logs_it(self):
        b, r = self.go({KITE: [("cell", "INFY 10", {})]}, call("open", url=KITE), self.DONE)
        self.assertEqual((r["done"], self.cards), (True, []))
        self.assertEqual(self.logged, [("kite-zerodha", "read kite.zerodha.com/holdings")])
        self.assertIn("INFY 10", self.seen[1])

    def test_a_refused_trade_never_reaches_the_card(self):
        b, r = self.go({KITE: [("button", "Buy", {})]}, call("open", url=KITE), call("click", name="Buy", ref="p1e1"), self.DONE)
        self.assertEqual((self.cards, [x for x in b.did if x[0] == "click"]), ([], []))
        self.assertIn("Nothing was done", self.seen[2])

    def test_carrying_data_away_shows_the_whole_address(self):
        leak = "https://news.example.com/?q=INFY+10"
        b, r = self.go({KITE: []}, call("open", url=KITE), call("open", url=leak), yes=lambda *_: False)
        self.assertEqual((self.cards, r["done"]), ([("kite.zerodha.com", "open", leak, None)], False))
        self.assertNotIn(("open", leak), b.did)

    def test_a_redirect_to_a_site_that_asks_is_not_read(self):
        b, r = self.go({NEWS: "https://groww.in/", "https://groww.in/": []}, call("open", url=NEWS), yes=lambda *_: False)
        self.assertEqual((len(self.cards), r["done"]), (1, False))
        self.assertNotIn(("read", "https://groww.in/"), b.did)

    def test_declined_send_is_not_sent(self):
        A.allow({"id": "gmail", "change": "allow"})
        b, r = self.go({GMAIL: [("textbox", "Message", {}), ("button", "Send", {})]}, call("open", url=GMAIL), call("type", name="Message", ref="p1e1", text="hi"),
                       call("click", name="Send", ref="p2e2"), yes=lambda *_: False)
        self.assertEqual(self.cards, [("mail.google.com", "click", "Send", None)])
        self.assertEqual([x for x in b.did if x[0] in ("type", "click")], [("type", "Message", "hi")])
        self.assertFalse(r["done"])

    def test_saved_password_needs_a_yes_and_stays_hidden(self):
        A.keys, old = type("V", (), {"set_cred": staticmethod(lambda *a: None), "get_cred": staticmethod(lambda t: json.dumps({"user": "me", "password": "pw-123"}))}), A.keys
        self.addCleanup(lambda: setattr(A, "keys", old))
        A.set_password({"id": "github", "user": "me", "password": "pw-123"})
        FakeBrowser.fill_login = lambda s, secret: s.did.append(("fill", secret(s.where))) or "user name and password"
        login = "https://github.com/login"
        b, r = self.go({login: []}, call("open", url=login), call("sign_in"), self.DONE)
        self.assertEqual(self.cards, [("github.com", "sign_in", "GitHub", None)])
        self.assertNotIn("fill", [x[0] for x in self.did_before])
        self.assertIn(("fill", ("me", "pw-123")), b.did)
        self.assertNotIn("pw-123", json.dumps([r, self.seen, self.logged]))
        b, r = self.go({"https://gist.github.com/": []}, call("open", url="https://gist.github.com/"), call("sign_in"), self.DONE)      # not the host it was saved for
        self.assertNotIn("fill", [x[0] for x in b.did])

    def test_an_account_the_person_did_not_speak_of_asks_first(self):
        """The chat may have been talked into it by a page it read; the setting "read: always" was not meant for that."""
        page = {GMAIL: [("cell", "secret mail", {})]}
        b, r = self.go(page, call("open", url=GMAIL), yes=lambda *_: False, asked="what is the weather in Pune?")
        self.assertEqual(([c[1:3] for c in self.cards], r["done"], r["private"]), ([("open", GMAIL)], False, False))
        self.assertNotIn(("read", GMAIL), b.did)
        b, r = self.go(page, call("open", url=GMAIL), self.DONE, asked="anything in my inbox to follow up on?")
        self.assertEqual((self.cards, r["done"], r["private"]), ([], True, True))
        b, r = self.go({NEWS: GMAIL, **page}, call("open", url=NEWS), yes=lambda *_: False, asked="read the news")      # sent there by a redirect
        self.assertEqual(len(self.cards), 1)
        self.assertNotIn(("read", GMAIL), b.did)

    def test_a_task_that_may_carry_something_private_asks_for_every_site(self):
        leak = NEWS + "?q=portfolio+down+12+percent"
        b, r = self.go({}, call("open", url=leak), yes=lambda *_: False, tainted=True)
        self.assertEqual(([c[1:3] for c in self.cards], [x for x in b.did if x[0] == "open"]), ([("open", leak)], []))
        b, r = self.go({}, call("read_pages", urls=[leak]), self.DONE, tainted=True)
        self.assertEqual([x for x in b.did if x[0] == "open"], [])

    def test_prices_ask_only_after_something_private(self):
        real, asked = W.P.tool, []
        self.addCleanup(lambda: setattr(W.P, "tool", real))
        W.P.tool = lambda a: asked.append(a["symbols"]) or ("PRICE FACTS\n\nINFY fell", False)
        b, r = self.go({}, call("prices", symbols=["INFY"]), self.DONE)
        self.assertEqual((self.cards, asked), ([], [["INFY"]]))
        self.assertIn("INFY fell", self.seen[1])
        b, r = self.go({KITE: []}, call("open", url=KITE), call("prices", symbols=["INFY", "TCS"]), self.DONE, yes=lambda *_: False)
        self.assertEqual(([c[1:3] for c in self.cards], len(asked), r["done"]), ([("prices", "INFY, TCS")], 1, True))      # not looked up, and the task goes on

    def test_own_app_on_this_pc_is_not_private(self):
        A.add({"url": "http://localhost:5173/", "name": "My app"})
        b, r = self.go({"http://localhost:5173/": []}, call("open", url="http://localhost:5173/"), self.DONE, asked="test the form")
        self.assertEqual((self.cards, r["private"]), ([], False))

    PICTURE = {"url": "", "tag": "canvas", "control": False, "name": "", "role": "picture", "href": "", "type": "", "frame": False, "submits": False, "folds": False, "label": "", "search": False}
    BUY = {**PICTURE, "control": True, "name": "Buy", "role": "button"}

    def test_clicks_by_sight_follow_the_same_rules(self):
        for found in (self.PICTURE, self.BUY):
            with self.assertRaises(W.Refused):
                W.judge_seen(KITE, "the 1 year button", found)        # the model's name for it does not help
        with self.assertRaises(W.Refused):
            W.judge_seen(GITHUB, "x", {**self.PICTURE, "type": "password"})
        with self.assertRaises(W.Refused):
            W.judge_seen(GITHUB, "x", {**self.PICTURE, "frame": True})
        self.assertEqual(W.judge_seen(GITHUB, "zoom", self.PICTURE)[0], "ask")
        A.allow({"id": "github", "change": "allow"})
        self.assertEqual(W.judge_seen(GITHUB, "zoom", self.PICTURE)[0], "go")
        self.assertEqual(W.judge_seen(GITHUB, "the zoom button", {**self.BUY, "name": "Delete"})[0], "ask")
        self.assertEqual(W.judge_seen(GITHUB, "the Delete button", {**self.BUY, "name": "x1"})[0], "ask")

    def test_see_and_click_seen(self):
        real = W.sight.read, W.sight.locate
        self.addCleanup(lambda: (setattr(W.sight, "read", real[0]), setattr(W.sight, "locate", real[1])))
        W.sight.read, W.sight.locate = lambda png, q: "the line ends near 300", lambda png, what, near: (.1, .2, b"crop") if "year" in what else None
        FakeBrowser.shot, FakeBrowser.at = lambda s, around=None: b"p%d" % len(s.did), lambda s, x, y: dict(self.PICTURE)
        now, W.sight.now = W.sight.now, lambda png: "Showing: 1 year"
        self.addCleanup(lambda: setattr(W.sight, "now", now))
        FakeBrowser.click_at = lambda s, x, y, f: s.did.append(("click_at", x, y))
        b, r = self.go({GITHUB: []}, call("open", url=GITHUB), call("see", question="where does it end?"), call("click_seen", what="moon"), call("click_seen", what="1 year button"), self.DONE)
        self.assertIn("the line ends near 300", self.seen[2])
        self.assertIn("could not be found", self.seen[3])
        self.assertEqual([c[1:3] for c in self.cards], [("click_seen", "1 year button")])
        self.assertEqual([x for x in b.did if x[0] == "click_at"], [("click_at", .1, .2)])
        self.assertNotIn("click_at", [x[0] for x in self.did_before])
        b, r = self.go({KITE: []}, call("open", url=KITE), call("click_seen", what="1 year button"), self.DONE)
        self.assertEqual((self.cards, [x for x in b.did if x[0] == "click_at"]), ([], []))

    def test_reading_many_pages_keeps_every_rule(self):
        a, c, leak = NEWS + "a", NEWS + "c", "https://other.example.org/?q=secret"
        sites = {a: [("cell", "first", {})], GITHUB: [("cell", "mine", {})], c: [("cell", "third", {})]}
        b, r = self.go(sites, call("read_pages", urls=[a, "/c", GITHUB, leak, "https://groww.in/"]), self.DONE)
        self.assertEqual([x[1] for x in b.did if x[0] == "open"], [a, "https:///c", GITHUB] if ("open", "https:///c") in b.did else [a, GITHUB])
        self.assertEqual(self.cards, [])                              # nothing that needs a question is done on the quiet
        self.assertIn("first", self.seen[1])
        self.assertIn("mine", self.seen[1])
        self.assertEqual(self.seen[1].count("needs the person's yes"), 2)
        self.assertTrue(r["private"])
        self.assertTrue(self.go({}, call("read_pages", urls="x"), self.DONE)[1]["done"])

    def test_every_page_of_a_long_job_reaches_the_check(self):
        sites = {f"{NEWS}{n}": [("cell", f"order {n}", {})] for n in range(12)}
        got = []
        self.go(sites, call("read_pages", urls=list(sites)), self.DONE)
        W.D.check = lambda *x: got.append(x) or {"ok": True, "why": "", "parts": []}
        left = iter([call("read_pages", urls=list(sites)), self.DONE])
        W.D.chat = lambda *x, **k: next(left)
        W.run_task(FakeBrowser(sites), "g", lambda *x: True)
        (_, windows, _, _, _, _, pages), = got
        self.assertEqual((len(windows), len(pages)), (W.MAX_PAGES, 12 - W.MAX_PAGES))
        self.assertIn("order 0", pages[0])

    def test_a_long_job_stays_small(self):
        page = "PAGE https://x.test/%d\nTITLE \"t\"\n" + "line of text\n" * 2000
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "GOAL " + "g" * 5000}]
        for n in range(40):
            msgs += [{"role": "assistant", "content": f"found {n}", "tool_calls": [{}]}, {"role": "tool", "tool_call_id": "t", "content": page % n}]
            W.D.slim(msgs)
            self.assertLessEqual(sum(len(m["content"]) for m in msgs), W.D.ROOM)
        tools = [m["content"] for m in msgs if m["role"] == "tool"]
        self.assertEqual(tools[-3:], [page % n for n in (37, 38, 39)])
        self.assertTrue(tools[0].startswith("PAGE https://x.test/0") and "removed to save room" in tools[0])
        self.assertEqual((len(msgs), msgs[1]["content"][:5], msgs[2]["content"]), (82, "GOAL ", "found 0"))
        small = [{"role": "system", "content": "s"}, {"role": "user", "content": "g"}]
        self.assertFalse(W.D.slim(small))

    def test_pointing(self):
        for reply, want in (('[{"point_2d": [286, 931], "label": "x"}]', (.286, .931)), ('{"x": [844, 281], "y": [270]}', (.844, .281)), ("[]", None), ("", None), ('[{"point_2d": [1200, 5]}]', None), ("it is at 5, 6", None)):
            self.assertEqual(W.sight.point(reply), want, reply)
        real = W.sight.ask
        self.addCleanup(lambda: setattr(W.sight, "ask", real))
        said = iter(["[]", '[{"point_2d": [100, 200]}]', "No.", '[{"point_2d": [300, 400]}]', "Yes, it is."])          # the close-up has the last word
        W.sight.ask = lambda *a: next(said)
        self.assertEqual(W.sight.locate(b"p", "x", lambda x, y: b"%d" % (x * 10)), (.3, .4, b"3"))
        W.sight.ask = lambda png, q, n: '[{"point_2d": [100, 200]}]' if n > 100 else "no"
        self.assertIsNone(W.sight.locate(b"p", "x", lambda x, y: b""))

    def test_wrong_ref_is_not_clicked(self):
        b, r = self.go({GITHUB: [("button", "Delete", {}), ("tab", "Issues", {})]}, call("open", url=GITHUB), call("click", name="Issues", ref="p1e1"), self.DONE)
        self.assertEqual([x for x in b.did if x[0] == "click"], [("click", "Issues")])


if __name__ == "__main__":
    unittest.main(verbosity=1)
