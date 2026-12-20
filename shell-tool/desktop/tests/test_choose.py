"""test_choose.py - the pick is right, nothing is skipped silently, and what is unclear is refused instead of guessed.

    python -I test_choose.py
"""
import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import choose as C                  # noqa: E402
import shell_mcp                    # noqa: E402

ROWS = [("Oakline", "46.50", 28, 100), ("Birch", "44.90", 35, 50), ("Novaseat", "47.20", 14, 200), ("Chairworks", "45.80", 18, 500), ("Terrafurn", "49.90", 10, 50), ("Lumen Seating", "46.10", 20, 150),
        ("Kestrel", "43.70", 42, 100), ("Alder House", "46.80", 21, 300), ("Redgate", "44.10", 19, 400)]
RULES = [{"field": "Price", "rule": "at most", "value": "14,500 EUR", "times": 300}, {"field": "delivery", "rule": "at most", "value": "21 days"}, {"field": "smallest order", "rule": "at most", "value": 300}]
BEST = {"field": "price", "want": "lowest"}


def options(rows=ROWS, price="EUR {}"):
    return [{"name": n, "values": {"price": price.format(p), "delivery": f"{d} days", "smallest order": f"{m} chairs"}} for n, p, d, m in rows]


def go(opts, rules=RULES, best=BEST):
    return C.tool({"options": opts, "conditions": rules, "best": best})


class Choose(unittest.TestCase):
    def test_the_supplier_the_model_skipped(self):
        for rows in (ROWS, ROWS[::-1], sorted(ROWS)):
            text, bad = go(options(rows))
            self.assertTrue(text.startswith("RESULT: Lumen Seating is the one to take") and not bad, text)
            for r in ROWS:
                self.assertIn(f"- {r[0]}: ", text)                    # every option is named with its reason
        self.assertIn("Oakline: no, delivery 28 is not at most 21", text)
        self.assertIn("Terrafurn: no, Price 49.90 x 300 = 14970 is not at most 14500", text)

    def test_against_plain_counting(self):
        for prices in itertools.permutations((3, 5, 7, 9)):
            rows = [(f"o{i}", p, d, 1) for i, (p, d) in enumerate(zip(prices, (10, 20, 30, 5)))]
            for limit in (4, 5, 10, 20, 30):
                fit = [(p, n) for n, p, d, _ in rows if d <= limit]
                text, _ = go(options(rows), [{"field": "delivery", "rule": "at most", "value": limit}])
                self.assertTrue(text.startswith(f"RESULT: {min(fit)[1]} is" if fit else "RESULT: none"), text)

    def test_missing_facts_and_ties_are_said(self):
        o = options()
        del o[6]["values"]["delivery"]
        self.assertIn("But Kestrel could not be judged", go(o)[0])
        text, _ = go(options([("A", "5", 1, 1), ("B", "5.00", 2, 1), ("C", "6", 1, 1)]))
        self.assertIn("A and B are equal", text)

    def test_what_is_unclear_is_refused(self):
        for price in ("46,10", "40-50 EUR", "about 4 or 5", "free", "1.234,50"):
            o = options()
            o[0]["values"]["price"] = price
            text, bad = go(o)
            self.assertTrue(bad and "Nothing was compared" in text, price)
        o = options()
        o[0]["values"]["price"] = "USD 46.50"
        self.assertIn("different units", go(o)[0])
        o[0]["values"]["price"] = "EUR 46.50 per chair"               # the same unit, said at more length
        self.assertFalse(go(o)[1])
        self.assertTrue(go(options(ROWS + ROWS[:1]))[1])
        for a in ({}, {"options": "x"}, {"options": options(), "conditions": [{"field": "colour", "rule": "at most", "value": 1}], "best": BEST}, {"options": options(), "conditions": [], "best": {"field": "price"}}, {"options": options(), "conditions": ["x"], "best": BEST}):
            self.assertTrue(C.tool(a)[1], a)

    def test_chat_has_it(self):
        self.assertIn("compare_options", [t["name"] for t in shell_mcp.TOOLS])


if __name__ == "__main__":
    unittest.main(verbosity=1)
