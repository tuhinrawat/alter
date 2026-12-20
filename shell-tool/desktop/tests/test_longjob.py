"""test_longjob.py - what eval_job.py found, as quick checks without the model: facts deep in a page reach the check, wrong ones do not pass,
tables are added up by code, an address the person typed needs no second yes, and an empty folder can be undone.

    python -I test_longjob.py
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(1, HERE)
import digest as G                  # noqa: E402
import files as F                   # noqa: E402
import test_web as T                # noqa: E402

W, D = T.W, T.W.D


def view(*rows):
    return {"title": "Shop", "controls": [{"role": r, "name": n, "value": None} for r, n in rows]}


FILL = [("paragraph", "Comfort design quality wood steel fabric colour style. " * 8)] * 12


class Evidence(unittest.TestCase):
    ABOUT = "Find the price and delivery time of the Bistro cafe chair. Answer: EUR 46.10, 20 days"

    def test_facts_deep_in_a_page_are_kept(self):
        t = W.excerpt(view(*FILL, ("paragraph", "The Bistro cafe chair costs EUR 46.10 per chair. Delivery takes 20 days."), *FILL), self.ABOUT)
        self.assertIn("EUR 46.10", t)
        self.assertIn("20 days", t)
        self.assertLess(len(t), 1200)
        self.assertNotIn("46.10", W.brief(view(*FILL, ("paragraph", "costs EUR 46.10"))))          # how it was lost before

    def test_what_contradicts_the_answer_is_kept_too(self):
        t = W.excerpt(view(*FILL, ("paragraph", "The Bistro cafe chair costs EUR 99.00 per chair, delivery time 60 days.")), self.ABOUT)
        self.assertIn("99.00", t)
        self.assertNotIn("46.10", t)                                  # the answer itself never becomes evidence

    def test_a_table_keeps_its_labels(self):
        t = W.excerpt(view(*FILL, ("cell", "Price per chair"), ("cell", "EUR 46.10"), ("cell", "Delivery"), ("cell", "20 days")), self.ABOUT)
        self.assertIn("Price per chair | EUR 46.10", t)
        self.assertIn("Delivery | 20 days", t)

    def test_short_page_is_whole(self):
        self.assertEqual(W.excerpt(view(("heading", "A"), ("paragraph", "b")), "x"), "Shop: A | b")


class Labels(unittest.TestCase):
    def split(self, goal, *values):
        real, D.chat = D.chat, lambda *a, **k: {"content": json.dumps({"parts": [{"part": "p", "values": list(values)}]})}
        self.addCleanup(lambda: setattr(D, "chat", real))
        return D.parts_of(goal)[0][1]

    def test_field_names_are_not_values(self):
        self.assertEqual(self.split('Change the supplier name to "Lumen Seating" and save', "supplier name", "Lumen Seating"), ["Lumen Seating"])
        self.assertEqual(self.split("Fill in: supplier name = Kestrel, quantity = 300", "supplier name", "Kestrel", "quantity", "300"), ["Kestrel", "300"])

    def test_texts_to_write_stay_exact(self):
        self.assertEqual(self.split('Type "Total" and "42" into the note', "Total", "42"), ["Total", "42"])
        self.assertEqual(self.split('Write "Total: 42"', "Total", "42"), ["Total", "42"])


class FalseAlarms(unittest.TestCase):
    WIN = {"app": "OrderApp", "title": "Order form - Cafe Office", "more": 0, "controls": [
        {"ref": "s1e1", "role": "Edit", "name": "Supplier", "value": "Oak", "length": 3, "range": None, "state": None, "scrolled": None, "enabled": True, "actions": []}]}

    def check(self, values, unasked, steps=()):
        real = D.chat
        self.addCleanup(lambda: setattr(D, "chat", real))
        D.chat = lambda *a, **k: {"content": json.dumps({"parts": [{"n": 1, "state": "met", "proof": ["A1"]}], "unasked": [{"id": i, "why": "w"} for i in unasked]})}
        return D.check("g", [(self.WIN, self.WIN)], list(steps), "", [("p", values)])["ok"]

    def step(self, action, control):
        return {"app": "x", "action": action, "control": control, "text": None, "result": "done"}

    def test_which_window_is_not_a_text_to_find(self):
        self.assertTrue(self.check(["Cafe Office: OrderApp"], []))
        for wrong in ("Elm", "OrderApp Elm", "Cafe Order"):           # a value that is really missing still fails
            self.assertFalse(self.check([wrong], []), wrong)

    def test_looking_twice_is_no_change(self):
        page = self.step("open", "https://shop.example.com/")
        self.assertTrue(self.check([], ["S2"], [page, page]))
        for s in (self.step("click", "Delete"), self.step("type", "Name"), self.step("open", "Calculator")):
            self.assertFalse(self.check([], ["S1"], [s]), s)


class Tables(unittest.TestCase):
    CSV = "date,branch,chairs\n2026-01-01,North,3\n2026-01-02,South,4\n2026-01-03,North,10\n"

    def test_added_up_by_code(self):
        t = G.table_facts(self.CSV)
        self.assertIn("3 rows", t)
        self.assertIn("chairs: total 17, lowest 3, highest 10", t)
        self.assertIn("branch North: 2 rows, chairs total 13", t)
        self.assertIn("price: total 0.3,", G.table_facts("a;price\nx;0.1\ny;0.2\n"))                 # no rounding dust

    def test_no_figures_when_unsure(self):
        for text in ("just a note\nwith, commas\nhere", "a,b\n1,2\n3\n", "a;b\nx;3,5\ny;1,5\n", "one line", ""):
            self.assertNotIn("total", G.table_facts(text), text)

    def test_the_model_gets_them_and_the_rule(self):
        seen, real = [], D.chat
        self.addCleanup(lambda: setattr(G.D, "chat", real))
        G.D.chat = lambda m, *a, **k: seen.append(m) or {"content": "ok"}
        G.study(self.CSV, "How many per branch?")
        self.assertIn("branch North: 2 rows, chairs total 13", seen[0][1]["content"])
        self.assertIn("Never add up", seen[0][0]["content"])


class Yes(T.Base):
    def visit(self, url, asked, tainted=True):
        cards, said = [], iter([T.call("open", url=url), T.call("finish", done=True, answer="a")])
        W.D.chat = lambda *a, **k: next(said)
        W.D.check = lambda *a, **k: {"ok": True, "why": "", "parts": []}
        W.run_task(T.FakeBrowser({url: [("heading", "H", {})]}), "g", lambda app, steps, why: cards.append(steps) or True, asked=asked, tainted=tainted)
        return len(cards)

    def test_an_address_the_person_typed(self):
        self.assertEqual(self.visit("https://shop.example.com/", "Look at https://shop.example.com/, please"), 0)

    def test_any_other_address_still_asks(self):
        for url in ("https://other.example.com/", "https://shop.example.com/?q=secret", "https://shop.example.com/secret"):
            self.assertEqual(self.visit(url, "Look at https://shop.example.com/"), 1, url)

    def test_accounts_keep_their_own_rule(self):
        self.assertEqual(self.visit(T.GITHUB, "Look at https://shop.example.com/"), 1)


class OneTask(unittest.TestCase):
    ASK = "Open %s and report the price, delivery time and warranty of the chair"

    def test_one_question_to_many_sites_is_one_task(self):
        import computer as C
        a, b = self.ASK % "https://a.example.com/", self.ASK % "https://b.example.com/x?y=1"
        self.assertTrue(C.same_question(a, b))
        for x, y in ((a, a), (a, self.ASK % "https://b.example.com/" + " and the colour"), ("Read my unread mail in Gmail", "Read my unread mail in Outlook"), ("Open https://a.example.com/", "Open https://b.example.com/")):
            self.assertFalse(C.same_question(x, y), (x, y))
        real, began = (C.start, list(C.active)), []
        self.addCleanup(lambda: (setattr(C, "start", real[0]), C.active.clear(), C.active.extend(real[1])))
        C.start = lambda *k: began.append(k) or (409, {"error": "full"})
        C.active[:] = [{"id": "t1", "by": "chat", "lane": "browser", "goal": a}]
        text, bad, _ = C.tool("use_browser", {"task": b, "wait": False}, "chat", "c", "")
        self.assertTrue(bad and "ONE task" in text and not began)
        C.tool("use_browser", {"task": b}, "code", "c", "")           # somebody else's task is no reason
        C.tool("use_browser", {"task": "Read my unread mail in Gmail", "wait": False}, "chat", "c", "")
        self.assertEqual(len(began), 2)


class Undo(unittest.TestCase):
    def test_an_empty_folder(self):
        with tempfile.TemporaryDirectory() as top:
            old, F.JOURNAL = F.JOURNAL, os.path.join(top, "undo-log")
            self.addCleanup(lambda: setattr(F, "JOURNAL", old))
            a, b = os.path.join(top, "New"), os.path.join(top, "New", "Inner")
            for i, full in (("20260101-000000-aaaa", False), ("20260102-000000-bbbb", True)):
                os.makedirs(b)
                if full:
                    open(os.path.join(b, "mine.txt"), "w").close()
                F.write(i, {"at": "2026-01-01T00:00", "done": [], "made": [a, b]})
                if full:
                    self.assertRaises(F.FileError, F.undo, i, lambda *_: True)                       # never a folder with something in it
                    self.assertTrue(os.path.exists(os.path.join(b, "mine.txt")))
                else:
                    self.assertEqual(F.undo(i, lambda *_: False)[1], True)                           # declined: nothing happens
                    self.assertTrue(os.path.isdir(b))
                    self.assertEqual(F.undo(i, lambda *_: True), ("Removed 2 of 2 empty folders.", False))
                    self.assertFalse(os.path.exists(a))


if __name__ == "__main__":
    unittest.main(verbosity=1)
