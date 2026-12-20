"""test_accounts.py - the Accounts rules: what may be read, changed and saved. No browser, no model, no real credentials.

    python -I test_accounts.py
"""
import json
import os
import sys
import tempfile
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import accounts as A      # noqa: E402


class AccountsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old, vault = (A.FILE, A.keys), {}
        self.addCleanup(lambda: (setattr(A, "FILE", old[0]), setattr(A, "keys", old[1])))
        A.FILE, self.vault = os.path.join(tmp.name, "accounts.json"), vault
        A.keys = type("Vault", (), {"set_cred": staticmethod(lambda t, s, c="": vault.__setitem__(t, s)), "get_cred": staticmethod(vault.get),
                                    "delete_cred": staticmethod(lambda t: vault.pop(t, None) is not None)})

    def refused(self, f, *a):
        with self.assertRaises(A.AccountError):
            f(*a)

    def test_catalog_is_sound(self):
        rows = A.catalog()
        self.assertGreater(len(rows), 200)
        ids = [x["id"] for x in rows]
        self.assertEqual(len(ids), len(set(ids)), [i for i in ids if ids.count(i) > 1])
        for x in rows:
            scheme, host, _ = A.split(x["url"])
            self.assertIn(x["kind"], A.KINDS, x)
            self.assertTrue(any(A.within(host, d) for d in x["domains"]), f"{x['name']}: {host} is not one of its own domains")
            self.assertTrue(scheme == "https" or A.is_local(host), x["name"])
        kind = {x["id"]: x["kind"] for x in rows}
        self.assertEqual([kind[i] for i in ("kite-zerodha", "indmoney", "hdfc-bank", "gmail", "tradingview", "github")], ["money", "money", "money", "mail", "normal", "normal"])

    def test_money_is_read_only_whatever_is_asked(self):
        a = A.add({"id": "kite-zerodha"})
        self.assertEqual((a["read"], a["change"]), ("allow", "never"))
        for change in ("allow", "ask"):
            self.refused(A.allow, {"id": "kite-zerodha", "change": change})
        self.refused(A.set_password, {"id": "kite-zerodha", "user": "u", "password": "p"})
        for url in ("https://kite.zerodha.com/orders", "https://groww.in/stocks", "https://netbanking.hdfcbank.com/x"):      # the last two were never added
            self.assertEqual(A.permission(url, "change"), "never", url)
        self.assertEqual(A.permission("https://groww.in/", "read"), "ask")
        d = A.load()                                                  # even if the file is edited by hand
        d["accounts"][0].update(change="allow")
        A.save(d)
        self.assertEqual(A.permission("https://kite.zerodha.com/", "change"), "never")

    def test_a_known_bank_cannot_be_added_as_harmless(self):
        a = A.add({"url": "https://netbanking.hdfcbank.com/netbanking/", "name": "my notes", "kind": "normal"})
        self.assertEqual((a["kind"], a["change"], a["can_save_password"]), ("money", "never", False))

    def test_lookalike_sites_get_nothing(self):
        A.add({"id": "github"})
        A.set_password({"id": "github", "user": "me", "password": "s3cret"})
        self.assertEqual(A.secret_for("github", "https://github.com/login"), ("me", "s3cret"))
        for url in ("http://github.com/login", "https://github.com.evil.test/login", "https://evilgithub.com/", "https://gist.github.com/", "https://github.co/", "https://github.com@evil.test/"):
            self.refused(A.secret_for, "github", url)
        self.assertIsNone(A.for_url("https://github.com.evil.test/"))
        self.assertIsNone(A.for_url("https://evilgithub.com/"))

    def test_who_is_signed_in(self):
        ac = lambda *d: {"domains": list(d)}      # noqa: E731
        got = [("SID", "google.com"), ("li_at", "www.linkedin.com"), ("auth_token", "notx.com"), ("at-acbin", "amazon.in"), ("_ga", "naukri.com")]
        for a, want in ((ac("google.com"), "yes"), (ac("youtube.com", "google.com"), "yes"), (ac("linkedin.com"), "yes"), (ac("x.com", "twitter.com"), "no"), (ac("naukri.com"), "no"), (ac("amazon.in"), "yes"),
                        (ac("primevideo.com", "amazon.com", "amazon.in"), "unknown"), (ac("livemint.com"), "unknown"), (ac("office.com", "live.com"), "no"), (ac(), "unknown")):
            self.assertEqual(A.login_state(a, got), want, a)

    def test_the_password_never_comes_back_out(self):
        A.add({"id": "github"})
        shown = A.set_password({"id": "github", "user": "me", "password": "s3cret-value"})
        self.assertTrue(shown["password"] is True)
        with open(A.FILE, encoding="utf-8") as f:
            everything = json.dumps([shown, A.overview(), A.for_url("https://github.com/")]) + f.read()
        self.assertNotIn("s3cret-value", everything)
        A.drop_password("github")
        self.assertEqual(self.vault, {})
        self.refused(A.secret_for, "github", "https://github.com/login")

    def test_main_email_saves_no_password(self):
        A.add({"id": "gmail"})
        self.refused(A.set_password, {"id": "gmail", "user": "u", "password": "p"})
        self.assertEqual(A.permission("https://mail.google.com/mail/u/0/", "change"), "ask")

    def test_adding_by_address(self):
        a = A.add({"url": "news.example.com/today"})
        self.assertEqual((a["url"], a["domains"], a["kind"]), ("https://news.example.com/today", ["news.example.com"], "normal"))
        self.refused(A.add, {"url": "https://news.example.com/other"})     # already there
        for bad in ("http://example.com", "file:///C:/x", "javascript:alert(1)", "https://u:p@example.com", "https://8.8.8.8/", "", "chrome://settings"):
            self.refused(A.add, {"url": bad})

    def test_own_app_on_localhost(self):
        A.add({"url": "http://localhost:5173/", "name": "My app"})
        self.assertIn(("localhost", 5173), A.local_pairs())
        self.assertEqual(A.for_url("http://127.0.0.1:5173/login")["name"], "My app")
        self.assertIsNone(A.for_url("http://localhost:8092/"))

    def test_did_the_person_speak_of_it(self):
        kite, gmail, github = (A.add({"id": i}) for i in ("kite-zerodha", "gmail", "github"))
        for a, yes, no in ((kite, ("analyse my Kite holdings", "how is my portfolio doing?", "open zerodha"), ("write a kitchen plan", "what is the news", "")),
                           (gmail, ("check Gmail", "anything in my inbox to follow up on?", "open mail.google.com"), ("search google for hotels", "emailing is hard")),
                           (github, ("look at my GitHub issues",), ("check my mail", "git status"))):
            for t in yes:
                self.assertTrue(A.mentioned(a, t), (a["name"], t))
            for t in no:
                self.assertFalse(A.mentioned(a, t), (a["name"], t))

    def test_the_closest_account_decides(self):
        A.add({"id": "gmail"})
        A.add({"id": "google-drive"})
        A.allow({"id": "google-drive", "read": "ask"})
        self.assertEqual((A.permission("https://mail.google.com/", "read"), A.permission("https://drive.google.com/x", "read")), ("allow", "ask"))
        _, gone = A.remove("gmail")
        self.assertEqual(gone, [])                                    # Drive still uses the Google sign-in
        self.assertEqual(A.remove("google-drive")[1], ["google.com"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
