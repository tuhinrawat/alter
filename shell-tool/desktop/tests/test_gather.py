"""test_gather.py - facts from many pages: only what really stands on the page counts, nothing leaves the site, and every rule of open applies.
Stand-in browser and model.

    python -I test_gather.py
"""
from contextlib import nullcontext
import json
import os
import re
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(1, HERE)
# The stand-in browser never uses Windows pipe handles or credentials.
windows_modules = {name: ModuleType(name) for name in ("frontier_keys", "msvcrt")}
with nullcontext() if sys.platform == "win32" else patch.dict(sys.modules, windows_modules):
    import test_web as T
    from desktop.browser import Browser


W = T.W
G, D = W.GA, W.D
SHOP, TERMS = "https://shop.example.com/", "https://shop.example.com/terms"
FIELDS = [{"name": "Price", "what": "price per chair"}, {"name": "Delivery", "what": "delivery time"}]


class Pages(T.FakeBrowser):
    """sites: address -> [(role, text, address of the link)]"""
    def read(self):
        self.did.append(("read", self.where))
        whole = self.sites.get(self.where, [])
        return {"url": self.where, "title": "Shop", "drawings": [], "more": 0, "dialog": "", "snap": 1, "whole": whole, "lines": [
            {"ref": "", "role": r, "name": t[:300], "value": None, "states": [], "can": []} for r, t, _ in whole]}


def reply(links=(), **fields):
    return {"content": json.dumps({"fields": {k: {"value": v[0], "line": v[1] + 1 if isinstance(v[1], int) else v[1]} if v else {"value": None} for k, v in fields.items()}, "links": [i + 1 for i in links]})}


class Gather(T.Base):
    def go(self, sites, urls, *answers, yes=True, asked=None, tainted=False):
        """The browser model calls gather and then finish; `answers` are what the model says about the pages, in order."""
        own, left, self.asked, self.cards = iter([T.call("gather", urls=urls, thing="the chair", fields=FIELDS), T.call("finish", done=True, answer="Done.")]), iter(answers), [], []

        def chat(msgs, tools=None, **k):
            if tools:
                self.last = msgs[-1]["content"]
                return next(own)
            self.asked.append(msgs[-1]["content"])
            return next(left)
        W.D.chat = chat

        def check(goal, windows, steps, answer, needs, pictures, pages, effort="low"):
            self.effort = effort
            self.windows, self.pages = windows, pages
            return {"ok": True, "why": "", "parts": []}
        W.D.check = check
        b = Pages(sites)
        r = W.run_task(b, "g", lambda app, steps, why: self.cards.append(steps) or yes, asked=asked, tainted=tainted)
        return b, r

    def test_the_facts_come_back_in_a_table_and_as_proof(self):
        b, r = self.go({SHOP: [("cell", "Price", ""), ("cell", "EUR 46.10", ""), ("StaticText", "It takes 20 days.", "")]}, [SHOP], reply(Price=("EUR 46.10", 1), Delivery=("20 days", 2)))
        self.assertIn(f"| Shop | EUR 46.10 | 20 days | {SHOP} |", r["summary"])
        self.assertIn("the page says: Price: EUR 46.10", self.pages[0])
        self.assertEqual((self.windows, self.cards, len(self.asked)), ([], [], 1))

    def test_same_title_pages_keep_their_actual_addresses_and_proof(self):
        north = SHOP + "north"
        north_final, west = SHOP + "north-policy", SHOP + "west"
        T.A.allow({"id": "github", "read": "ask"})
        _, result = self.go(
            {north: north_final, north_final: [("cell", "EUR 12 in 3 days", "")], west: [("cell", "EUR 18 in 5 days", "")]},
            [north, west, T.GITHUB],
            reply(Price=("EUR 12", 0), Delivery=("3 days", 0)), reply(Price=("EUR 18", 0), Delivery=("5 days", 0)),
        )
        a, b, unread = result["sources"]
        self.assertEqual((a["title"], b["title"]), ("Shop", "Shop"))
        self.assertEqual((a["requested"], a["url"], b["requested"], b["url"]), (north, north_final, west, west))
        self.assertEqual((a["facts"][0]["value"], a["facts"][0]["url"]), ("EUR 12", north_final))
        self.assertEqual((b["facts"][0]["value"], b["facts"][0]["url"]), ("EUR 18", west))
        self.assertIn("EUR 12 in 3 days", a["facts"][0]["quote"])
        self.assertIn("EUR 18 in 5 days", b["facts"][0]["quote"])
        self.assertEqual((unread["requested"], unread["status"], unread["facts"]), (T.GITHUB, "unread", []))
        self.assertIn("Unread", result["summary"])

    def test_navigation_during_the_snapshot_cannot_label_one_pages_text_as_another(self):
        frame = {"frameTree": {"frame": {"id": "tab", "loaderId": "start", "url": SHOP}}}
        changed = {"frameTree": {"frame": {"id": "tab", "loaderId": "next", "url": TERMS}}}
        reads = iter([frame, changed])

        def page(method, timeout=0, **args):
            if method == "Page.getFrameTree":
                return next(reads)
            if method == "Accessibility.getFullAXTree":
                return {"nodes": [{"nodeId": "1", "role": {"value": "StaticText"}, "name": {"value": "Old page"}}]}
            return {"result": {"value": [TERMS, "Shop"] if args["expression"] == "[location.href, document.title]" else []}}

        browser = SimpleNamespace(page=page, snap=0, dialog="")
        with self.assertRaises(W.BrowserError) as caught:
            Browser.read(browser)
        self.assertEqual(caught.exception.code, "stale")
        self.assertEqual(browser.refs, {})

    def test_a_value_that_is_not_on_the_page_never_counts(self):
        for wrong in ("EUR 45.10", "6.10", "EUR 46.1", "EUR 46", "46.10 per table"):
            b, r = self.go({SHOP: [("StaticText", "The chair costs EUR 46.10 now.", "")]}, [SHOP], reply(Price=(wrong, 0), Delivery=None), reply(Price=(wrong, 0), Delivery=None))
            self.assertIn(f"| Shop | not found | not found | {SHOP} |", r["summary"], wrong)
            self.assertIn("does not stand in line 1", self.asked[1])

    def test_a_wrong_line_number_is_put_right_only_if_there_is_one_place(self):
        rows = [("StaticText", t, "") for t in ("The chair costs EUR 46.10.", "Hello", "EUR 9", "Old: EUR 9")]
        self.assertEqual([G.proved("EUR 46.10", 1, rows), G.proved("EUR 9", 1, rows), G.proved("EUR 9", 3, rows), G.proved("EUR 9", "x", rows), G.proved("EUR 9", -1, rows)], [0, None, 3, None, None])

    def test_the_end_of_a_long_paragraph_is_read(self):
        b, r = self.go({SHOP: [("StaticText", "word " * 400 + "costs EUR 46.10 and takes 20 days", "")]}, [SHOP], reply(Price=("EUR 46.10", 0), Delivery=("20 days", 0)))
        self.assertIn("| EUR 46.10 | 20 days |", r["summary"])
        self.assertLess(len(self.pages[0]), 800)

    def test_a_long_page_is_read_in_parts_the_likely_one_first(self):
        rows = [("StaticText", "comfort wood steel " * 12, "")] * 200 + [("StaticText", "The price per chair is EUR 46.10, delivery time 20 days.", "")] + [("StaticText", "comfort wood steel " * 12, "")] * 200
        b, r = self.go({SHOP: rows}, [SHOP], reply(Price=("EUR 46.10", 200), Delivery=("20 days", 200)))
        self.assertEqual(len(self.asked), 1)
        self.assertIn("EUR 46.10", self.asked[0])

    def test_the_rest_behind_a_link_of_the_same_site(self):
        b, r = self.go({SHOP: [("StaticText", "EUR 46.10", ""), ("link", "Delivery", TERMS)], TERMS: [("StaticText", "20 days", "")]}, [SHOP],
                       reply([1], Price=("EUR 46.10", 0), Delivery=None), reply(Delivery=("20 days", 0)))
        self.assertIn(f"| EUR 46.10 | 20 days | {SHOP} and {TERMS} |", r["summary"])
        self.assertNotIn("Price", self.asked[1].split("PAGE")[0])     # only what is still missing is asked for

    def test_no_link_leads_away_from_the_site(self):
        for away in ("https://evil.example.org/", "http://shop.example.com/", "https://shop.example.com:8443/", "javascript:alert(1)", "file:///C:/x"):
            b, r = self.go({SHOP: [("link", "Delivery", away)]}, [SHOP], reply([0], Price=None, Delivery=None))
            self.assertEqual([x for x in b.did if x[0] == "open"], [("open", SHOP)], away)

    def test_what_needs_a_yes_is_not_opened(self):
        b, r = self.go({}, [T.NEWS + "?q=secret"], tainted=True)
        self.assertEqual([x for x in b.did if x[0] == "open"], [])
        self.assertIn("needs the person's yes", r["summary"])
        b, r = self.go({}, [T.GITHUB], asked="compare two shops")     # an account the person did not speak of
        self.assertEqual([x for x in b.did if x[0] == "open"], [])

    def test_bad_answers_of_the_model(self):
        for bad in ("", "no idea", "[]", '{"fields": []}', '{"fields": {"Price": "EUR 46.10"}}', '{"fields": {"Other": {"value": "EUR 46.10", "line": 0}}, "links": "x"}', '{"fields": {}, "links": [99, -1, "a"]}'):
            b, r = self.go({SHOP: [("StaticText", "EUR 46.10", "")]}, [SHOP], {"content": bad}, {"content": bad})
            self.assertIn("| Shop | not found | not found |", r["summary"], bad)

    def test_the_check_hears_whether_the_thing_is_on_the_page(self):
        self.go({SHOP: [("StaticText", "The chair, EUR 5", "")]}, [SHOP], reply(Price=("EUR 5", 0), Delivery=None))
        self.assertIn('"chair" stands on this page', self.pages[0])
        self.go({SHOP: [("StaticText", "Armchairs, EUR 5", "")]}, [SHOP], reply(Price=("EUR 5", 0), Delivery=None))
        self.assertIn('"chair" does NOT stand on this page', self.pages[0])

    def test_the_short_check_is_only_for_proved_facts(self):
        self.go({SHOP: [("StaticText", "EUR 5", "")]}, [SHOP], reply(Price=("EUR 5", 0), Delivery=None))
        self.assertEqual(self.effort, "none")
        own = iter([T.call("gather", urls=[SHOP], thing="x", fields=FIELDS), T.call("open", url=TERMS), T.call("finish", done=True, answer="a")])      # a page it read by itself
        W.D.chat = lambda m, tools=None, **k: next(own) if tools else reply(Price=None, Delivery=None)
        W.run_task(Pages({SHOP: [], TERMS: [("StaticText", "20 days", "")]}), "g", lambda *a: True)
        self.assertEqual(self.effort, "low")

    def test_title_and_heading_are_one_place(self):
        rows = [("title", "Oak", ""), ("heading", "Oak", ""), ("StaticText", "Oak is fine", "")]
        self.assertEqual((G.proved("Oak", 9, rows[:2]), G.proved("Oak", 9, rows)), (0, None))

    def test_many_pages_keep_their_own_facts(self):
        urls = [f"https://s{n}.example.com/" for n in range(30)]
        b, r = self.go({u: [("StaticText", f"EUR {n}.50 in {n + 1} days", "")] for n, u in enumerate(urls)}, urls, *[reply(Price=(f"EUR {n}.50", 0), Delivery=(f"{n + 1} days", 0)) for n in range(30)])
        for n, u in enumerate(urls):
            self.assertIn(f"| EUR {n}.50 | {n + 1} days | {u} |", r["summary"])
        self.assertEqual(len(re.findall("not found", r["summary"])), 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
