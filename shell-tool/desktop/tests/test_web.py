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
        self.sites, self.at, self.did, self.n = sites, "about:blank", [], 0

    def url(self):
        return self.at

    def open(self, url):
        self.did.append(("open", url))
        self.at = self.sites.get(url, url) if isinstance(self.sites.get(url), str) else url

    def read(self):
        self.n += 1
        self.did.append(("read", self.at))
        self.rows = {f"p{self.n}e{i}": (r, n, a) for i, (r, n, a) in enumerate(self.sites.get(self.at, []), 1)}
        return {"url": self.at, "title": "T", "more": 0, "dialog": "", "snap": self.n, "lines": [
            {"ref": k, "role": r, "name": n, "value": None, "states": [], "can": ["type"] if r in ("textbox", "searchbox") else ["click"]} for k, (r, n, _) in self.rows.items()]}

    def about(self, ref, role, name):
        return {"href": "", "type": "", "label": "", "submits": False, "search": False, "folds": False, **self.rows[ref][2]}

    def click(self, ref, role, name):
        href = self.rows[ref][2].get("href")
        self.did.append(("click", name))
        if href:
            self.at = href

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
    def go(self, sites, *replies, yes=lambda *_: True, asked=None):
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
        r = W.run_task(b, "g", confirm, log=lambda *x: self.logged.append(x), asked=asked)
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
        FakeBrowser.fill_login = lambda s, secret: s.did.append(("fill", secret(s.at))) or "user name and password"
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

    def test_own_app_on_this_pc_is_not_private(self):
        A.add({"url": "http://localhost:5173/", "name": "My app"})
        b, r = self.go({"http://localhost:5173/": []}, call("open", url="http://localhost:5173/"), self.DONE, asked="test the form")
        self.assertEqual((self.cards, r["private"]), ([], False))

    def test_wrong_ref_is_not_clicked(self):
        b, r = self.go({GITHUB: [("button", "Delete", {}), ("tab", "Issues", {})]}, call("open", url=GITHUB), call("click", name="Issues", ref="p1e1"), self.DONE)
        self.assertEqual([x for x in b.did if x[0] == "click"], [("click", "Issues")])


if __name__ == "__main__":
    unittest.main(verbosity=1)
