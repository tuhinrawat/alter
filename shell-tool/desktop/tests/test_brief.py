"""test_brief.py - the morning brief with made-up accounts: what may be read, what is kept of it, what stands out, and when it runs. No model, no internet."""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402,F401  (loads the modules in the order the host does)
import brief as R              # noqa: E402
from desktop import web as W   # noqa: E402

ACC = [{"id": "broker", "name": "Broker", "url": "https://broker.test/", "domains": ["broker.test"], "kind": "money", "read": "allow", "change": "never"},
       {"id": "slow", "name": "Slow bank", "url": "https://slow.test/", "domains": ["slow.test"], "kind": "money", "read": "ask", "change": "never"},
       {"id": "shop", "name": "Shop", "url": "https://shop.test/", "domains": ["shop.test"], "kind": "money", "group": "Shopping, food and travel", "read": "allow", "change": "never"},
       {"id": "gmail", "name": "Gmail", "url": "https://mail.google.com/", "domains": ["google.com"], "kind": "mail", "read": "allow", "change": "ask"}]
TEXT = "Holdings in USD. Acme Corp (ACME): 10 shares, price $20.50, value $205.00, invested $150.00. Beta Ltd (BETA): 1,000 shares, price $3.00, value $3,000.00, invested $2,500.00. Total current value $3,205.00."
GOT = {"currency": "USD", "total_value": 3205, "holdings": [{"name": "Acme Corp", "symbol": "ACME", "quantity": 10, "price": 20.5, "value": 205, "invested": 150},
                                                            {"name": "Beta Ltd", "symbol": "BETA", "quantity": 1000, "price": 3, "value": 3000, "invested": 2500}]}
MAILS = "1. Asha Rao - \"Contract draft\" - 19 Dec - asks for comments. 2. City Electric - \"Bill due\" - 18 Dec - to be paid."


def day(n):
    return dt.date(2026, 12, 18) - dt.timedelta(n)


class Base(unittest.TestCase):
    def put(self, where, name, value):
        old = getattr(where, name)
        setattr(where, name, value)
        self.addCleanup(setattr, where, name, old)

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.put(R, "DIR", os.path.join(t.name, "briefs"))
        self.put(R, "SETTINGS", os.path.join(t.name, "brief.json"))
        self.put(R.A, "load", lambda: {"accounts": [dict(a) for a in ACC], "log": []})
        R.run.update(on=False, now="", stop=False)


class Copying(Base):
    def say(self, *answers):
        left = list(answers)
        self.put(R.D, "chat", lambda m, t, **k: {"tool_calls": [{"function": {"name": t[0]["function"]["name"], "arguments": json.dumps(left.pop(0) if len(left) > 1 else left[0])}}]})

    def test_holdings(self):
        self.say(GOT)
        rows, total, cur, dropped = R.holdings_in(TEXT, "Broker")
        self.assertEqual((len(rows), total, cur, dropped, rows[1]["quantity"]), (2, 3205.0, "USD", 0, 1000.0))

    def test_what_is_not_in_the_text_is_dropped(self):
        bad = json.loads(json.dumps(GOT))
        bad["holdings"][0].update(value=999, symbol="FAKE")
        bad["holdings"].append({"name": "Invented Inc", "quantity": 10, "price": 3})
        bad["total_value"] = 4000
        self.say(bad)
        rows, total, _, dropped = R.holdings_in(TEXT, "Broker")
        self.assertEqual(([r["name"] for r in rows], rows[0]["symbol"], rows[0]["value"], total, dropped), (["Acme Corp", "Beta Ltd"], "", 205.0, None, 3))      # its value is worked out from quantity and price
        self.say({"mails": [{"sender": "Asha Rao", "subject": "Contract draft", "why": "comments"}, {"sender": "Asha Rao", "subject": "Wire me money", "why": "x"}]})
        rows, dropped = R.mails_in(MAILS)
        self.assertEqual(([m["subject"] for m in rows], dropped), (["Contract draft"], 1))

    def test_a_number_without_its_comma_and_a_second_try(self):
        text = "City Electric | Your bill of Rs 2,310 is due | 18 Dec | NEEDS YOU - pay. Asha | Draft | 19 Dec | NEEDS YOU - comment. In all 2 NEEDS YOU."
        bill, draft = {"sender": "City Electric", "subject": "Your bill of Rs 2310 is due", "why": "pay"}, {"sender": "Asha", "subject": "Draft", "why": "comment"}
        self.say({"mails": [bill, draft]})
        self.assertEqual(([m["subject"] for m in R.mails_in(text)[0]], R.needing(text)), (["Your bill of Rs 2,310 is due", "Draft"], 2))
        self.say({"mails": [draft]}, {"mails": [bill, draft]})
        self.assertEqual(len(R.mails_in(text)[0]), 2)

    def test_the_same_subject_written_differently(self):
        self.say({"mails": [{"sender": "City Electric", "subject": "Your bill of Rs. 2,310 is due - 24 Dec", "why": "pay"}]})
        self.assertEqual(R.mails_in("City Electric | “Your bill of ₹2,310 is due – 24 Dec” | 18 Dec | NEEDS YOU: pay")[1], 0)

    def test_a_row_that_does_not_add_up_is_marked(self):
        bad = json.loads(json.dumps(GOT))
        bad["holdings"][0]["value"] = 3000
        self.say(bad)
        self.assertIn("odd", R.holdings_in(TEXT, "Broker")[0][0])


class Market(Base):
    def test_only_a_share_whose_price_fits(self):
        rows = [(day(n), p, p, p, p, 1) for n, p in ((400 - i, 20.0) for i in range(399))] + [(day(0), 21, 21, 21, 21.0, 1)]
        self.put(R.P, "resolve", lambda t: ("ACME.NS", ["ACME (Acme, NYQ)"]))
        self.put(R.P, "history", lambda s: {"symbol": s, "name": "Acme Corp", "currency": "USD" if s == "ACME" else "INR", "exchange": "", "rows": rows})
        h = {"symbol": "ACME", "name": "Acme Corp", "price": 20.9, "currency": "USD"}
        R.market(h)
        self.assertEqual((h["market"]["symbol"], round(h["market"]["day"], 6)), ("ACME", 5.0))                # the one in rupees is another share
        h = {"symbol": "ACME", "name": "Acme Corp", "price": 90.0, "currency": "USD"}
        R.market(h)
        self.assertNotIn("market", h)

    def test_headlines_are_recent_and_about_it(self):
        now = time.time()
        n = lambda title, tags, age=1, link="https://n.test/": {"title": title, "relatedTickers": tags, "providerPublishTime": now - age * 86400, "link": link + title[:9].replace(" ", ""), "publisher": "P"}      # noqa: E731
        rows = [n("Acme wins order", ["ACME", "X", "Y", "Z"]), n("Ten shares to watch", ["ACME", "X", "Y", "Z"]), n("Old Acme story", ["ACME"], 9), n("Quiet quarter", ["ACME", "X"], 2), n("Acme trick", ["ACME"], 1, "javascript:")]
        self.put(R.P, "get", lambda url: json.dumps({"news": rows}).encode())
        self.assertEqual([x["title"] for x in R.news({"market": {"symbol": "ACME", "name": "Acme Corp"}})], ["Acme wins order", "Quiet quarter"])


class Making(Base):
    def go(self, tasks, **s):
        R.save({**R.DEFAULTS, "holdings": ["broker", "slow"], "mail": ["gmail"], **s})
        self.goals = []
        self.put(R.C, "run_quiet", lambda goal, by, proof=None: (self.goals.append(goal), tasks.pop(0))[1])
        self.put(R, "pull", lambda text, tool: GOT if tool is R.HOLDINGS else {"mails": [{"sender": "City Electric", "subject": "Bill due", "when": "18 Dec", "why": "to be paid"}]})
        return R.make()

    def test_a_whole_brief(self):
        def market(h):
            h["market"] = {"symbol": h["symbol"], "name": h["name"], "day": -6.0 if h["symbol"] == "BETA" else 0.5, "on": "2026-12-18", "week": 1.0, "month": 2.0, "year": 3.0, "from_high": -20, "from_low": 30, "trend": "t"}
        self.put(R, "market", market)
        self.put(R, "news", lambda h: [{"title": "x", "link": "https://n.test/1", "share": h["symbol"], "at": 1, "by": "P"}])
        b = self.go([{"done": True, "verified": True, "summary": TEXT, "why": ""}, {"done": True, "verified": True, "summary": MAILS, "why": ""}], web=True)
        self.assertEqual(b["look"], ["BETA: -6.0% on 18 Dec", "1 email may need a reply or an action"])
        self.assertEqual((b["totals"][0]["value"], b["totals"][0]["invested"], len(b["news"])), (3205.0, 2650.0, 1))
        self.assertEqual(b["problems"], ["Slow bank: not read, because its Read setting is not Always"])
        self.assertEqual(len(self.goals), 2)                                                # the one that asks first was not opened
        self.assertEqual(R.one(b["id"])["look"], b["look"])
        self.assertIsNone(R.one("../brief"))

    def test_nothing_goes_out_unless_switched_on(self):
        self.put(R.P, "get", lambda *a: self.fail("asked the internet"))
        b = self.go([{"done": True, "verified": False, "summary": TEXT, "why": "unsure"}, {"done": False, "verified": False, "summary": "needs a sign-in", "why": ""}])
        self.assertEqual((b["news"], b["mail"]), ([], []))
        self.assertTrue(any("could not confirm" in p for p in b["problems"]) and any("needs a sign-in" in p for p in b["problems"]), b["problems"])

    def test_missing_holdings_are_noticed(self):
        self.put(R, "holdings_in", lambda *a: ([{"account": "Broker", "name": "Acme", "symbol": "", "currency": "USD", "quantity": 1, "price": 5, "value": 5, "invested": 5}], 100.0, "USD", 0))
        b = self.go([{"done": True, "verified": True, "summary": TEXT, "why": ""}] * 2)
        self.assertTrue(any("Something may be missing" in p for p in b["problems"]))


class InChat(Base):
    def test_read_in_chat(self):
        self.assertTrue(R.tool({})[1])                                                      # none yet
        os.makedirs(R.DIR)
        b = {"id": "2026-12-20-083000-ab12", "at": time.time(), "sources": [{"name": "Broker", "done": True, "checked": True}], "problems": [], "look": ["BETA: -6.0%"], "news": [], "totals": [{"account": "Broker", "value": 3205.0, "currency": "USD", "invested": None}],
             "holdings": [{"name": "Beta Ltd", "symbol": "BETA", "quantity": 1000.0, "price": 3.0, "value": 3000.0, "invested": None, "currency": "USD"}], "mail": [{"sender": "Asha", "subject": "Draft", "why": "comments", "when": ""}]}
        with open(os.path.join(R.DIR, b["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(b, f)
        text, bad, private = R.tool({})
        self.assertTrue(private and not bad and text.startswith("PRIVATE") and "quantity 1000.0" in text and "EMAIL from Asha" in text, text)


class Clock(Base):
    def test_when(self):
        s = {**R.DEFAULTS, "on": True, "time": "08:30", "days": [0, 1, 2, 3, 4]}
        at = lambda d, h, m=0: dt.datetime(2026, 12, d, h, m)      # noqa: E731
        for now, want in ((at(21, 8, 29), False), (at(21, 8, 30), True), (at(21, 12, 30), True), (at(21, 12, 31), False), (at(20, 9), False)):      # the 20th is a Sunday
            self.assertEqual(R.due(now, s), want, now)
        self.assertFalse(R.due(at(21, 9), {**s, "last_day": "2026-12-21"}))
        self.assertFalse(R.due(at(21, 9), {**s, "on": False}))

    def test_settings(self):
        self.assertEqual(R.change({"on": True})[0], 400)                                    # nothing ticked yet
        self.assertEqual(R.change({"time": "8:3"})[0], 400)
        self.assertEqual([c["id"] for c in R.choices()["holdings"]], ["broker", "slow"])        # a shop is a money site, but holds no shares
        code, d = R.change({"holdings": ["broker", "shop", "gmail", "nope"], "mail": ["gmail"], "on": True, "time": "00:00"})
        self.assertEqual((code, d["settings"]["holdings"], d["settings"]["mail"]), (200, ["broker"], ["gmail"]))
        self.assertFalse(R.due(dt.datetime.now().replace(hour=1), R.load()))                # its time today is over: tomorrow


class OnlyReads(Base):
    def test_mail_addresses(self):
        for url, ok in ((R.INBOX, True), ("https://mail.google.com/mail/u/0/#inbox", True), ("https://mail.google.com/mail/u/1/#inbox/p2", True), ("https://mail.google.com/", False), ("https://mail.google.com/mail/u/0/#inbox/FMfcgzQbfVxKLmNpQrStUvWxYz", False),
                        ("https://mail.google.com/mail/u/0/#search/x/FMfcgzQbfVxKLmNpQrStUvWxYz", False), ("https://mail.google.com/mail/u/0/?ui=2&view=pt&th=18f", False), ("https://mail.google.com/mail/u/0/#trash", False), ("https://broker.test/holdings", True)):
            self.assertEqual(W.quiet_url(url), ok, url)

    def test_no_other_tools_and_no_questions(self):
        calls = iter([("open", {"url": "https://broker.test/", "why": "w"}), ("click", {"name": "Sell", "ref": "r1", "why": "w"}), ("open", {"url": "https://evil.test/?d=205", "why": "w"}), ("open", {"url": "https://slow.test/", "why": "w"}),
                      ("finish", {"done": True, "answer": "ok"})])
        offered, opened, results = [], [], []

        def chat(msgs, tools, **k):
            offered.append({t["function"]["name"] for t in tools})
            results.append(msgs[-1]["content"])
            name, a = next(calls)
            return {"tool_calls": [{"id": "x", "function": {"name": name, "arguments": json.dumps(a)}}]}

        class Page:
            now = "about:blank"

            def open(self, url):
                opened.append(url)
                self.now = url

            def url(self):
                return self.now

            def read(self):
                return {"url": self.now, "title": "T", "lines": [{"ref": "r1", "role": "button", "name": "Sell", "value": None, "states": [], "can": ["click"]}], "more": 0, "dialog": "", "snap": 1, "drawings": []}
        self.put(W.D, "chat", chat)
        self.put(W.D, "check", lambda *a, **k: {"ok": True, "why": "", "parts": []})
        r = W.run_task(Page(), "read it", lambda *a: self.fail("somebody was asked"), quiet=True)
        self.assertTrue(r["done"])
        self.assertEqual(opened, ["https://broker.test/"])
        self.assertTrue(all(o == W.QUIET for o in offered), offered)
        self.assertIn("only reads", results[2])
        self.assertTrue("nobody is asked" in results[3] and "nobody is asked" in results[4], results[3:])


if __name__ == "__main__":
    unittest.main(verbosity=1)
