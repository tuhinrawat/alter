"""test_reports.py - Excel and Word files: the rules, the arithmetic, and with --office the real programs.

    python -I test_reports.py            fast, opens nothing
    python -I test_reports.py --office   also lets the installed Excel and Word open the files, invisibly; keeps them in the folder given by
                                         REPORTS_KEEP with a PDF of each, to look at
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from xml.dom import minidom

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import reports as R      # noqa: E402

OFFICE = "--office" in sys.argv
COLS = [{"name": "Stock"}, {"name": "Quantity", "type": "number"}, {"name": "Average price", "type": "money"}, {"name": "Price now", "type": "money"},
        {"name": "Invested", "type": "money", "formula": "={Quantity}*{Average price}", "total": True}, {"name": "Value", "type": "money", "formula": "={Quantity}*{Price now}", "total": True},
        {"name": "Profit", "type": "money", "formula": "={Value}-{Invested}", "total": True, "signed": True}, {"name": "Profit %", "type": "percent", "formula": "={Profit}/{Invested}", "total": True, "signed": True},
        {"name": "Bought", "type": "date"}]
ROWS = [["INFY", 10, "1,500", 1620, "2025-03-14"], ["TCS", 4, 3900, "₹3,510.50", "2025-06-02"], ["HDFC Bank", 120, 800, 876.5, "2024-11-20"], ["=HYPERLINK(\"https://evil.test\",\"x\")", 50, 410, 455, None]]
SHEET = {"name": "Holdings", "title": "Made-up holdings", "columns": COLS, "rows": ROWS, "chart": {"type": "bar", "labels": "Stock", "values": ["Invested", "Value"], "title": "Invested and value"}}
INVESTED, VALUE = 15000 + 15600 + 96000 + 20500, 16200 + 14042 + 105180 + 22750
DOC = """# Made-up portfolio report
The portfolio is **up**, with *one* loser. See [the source](https://example.com/a?b=1&c=2) and `code`.

## Holdings
| Stock | Change | Note |
|---|---:|---|
| INFY | +8.0% | fine & good |
| TCS | -10.0% | a <b>tag</b> that must stay text |

## What stands out
1. First
2. Second
   - a detail
   - another

A new list:
1. Starts at one again

---
```
x = 1 < 2
```
"""


class Rules(unittest.TestCase):
    def tidy(self, **kw):
        return R.tidy_sheet({**SHEET, **kw}, 1, set())

    def test_worked_out_here(self):
        s = self.tidy()
        self.assertEqual([r[4] for r in s["rows"]], [15000, 15600, 96000, 20500])
        self.assertAlmostEqual(s["total"][4], INVESTED)
        self.assertAlmostEqual(s["total"][5], VALUE)
        self.assertAlmostEqual(s["total"][7], (VALUE - INVESTED) / INVESTED)                # of the totals, not a sum of percentages
        self.assertAlmostEqual(s["rows"][1][7], (3510.5 - 3900) / 3900)
        self.assertEqual(s["rows"][0][8].isoformat(), "2025-03-14")

    def test_formulas(self):
        names = ["A", "B c"]
        for f, v, want in (("={A}*2+1", (3, 0), 7), ("=IF({B c}=0,0,{A}/{B c})", (3, 0), 0), ("=ROUND({A}/{B c},2)", (1, 3), .33), ("=-{A}^2", (3, 0), None), ("={A}/{B c}", (1, 0), None), ("=MAX({A},{B c},5)", (1, 9), 9), ("=ROUND(2.5*{A},0)", (1, 0), 3),
                           ("=ROUND(-2.5*{A},0)", (1, 0), -3), ("=IF({A}<>{B c},1,2)", (1, 1), 2)):
            got = R.work_out(R.pieces(f, names), v)
            if f != "=-{A}^2":                                        # Excel and Python disagree on this one: the comparison with Excel reports it
                self.assertEqual(None if got is None else round(got, 9), want, f)
        self.assertEqual(R.for_excel(R.pieces("={a}*{b  C}", names), 7, lambda i: "ABC"[i], 5, 8), "=A7*B7")
        self.assertEqual(R.for_excel(R.pieces("={A}/{Total of a}", names), 7, lambda i: "ABC"[i], 5, 8), "=A7/SUM(A$5:A$8)")
        for bad in ("{A}*2", "=WEBSERVICE(\"https://evil.test\")", "=HYPERLINK({A})", "={C}", "=A1*2", "='[x.xlsx]S'!A1", "={A}&\"x\"", "=cmd|' /C calc'!A0", "=INDIRECT({A})", "=", "=Sheet2!{A}", "={A}*", "=({A}"):
            with self.assertRaises(R.ReportError, msg=bad):
                R.work_out(R.pieces(bad, names), (1, 2))

    SHARE = {"name": "Share", "columns": [{"name": "What"}, {"name": "Amount", "type": "money", "total": True}, {"name": "Share", "type": "percent", "formula": "={Amount}/{total of Amount}", "total": True},
                                          {"name": "Left", "type": "money", "formula": "={total of Amount}-{Amount}"}, {"name": "Of left", "type": "percent", "formula": "={Left}/{sum of Left}"}], "rows": [["Rent", 30000], ["Food", 12000], ["Travel", 8000]]}

    def test_share_of_a_total(self):
        s = R.tidy_sheet(self.SHARE, 1, set())
        self.assertEqual([r[2] for r in s["rows"]], [.6, .24, .16])
        self.assertEqual((s["total"][1], s["total"][2]), (50000, 1))
        self.assertEqual([r[4] for r in s["rows"]], [.2, .38, .42])

    def test_percent_is_never_counted_twice(self):
        loan = lambda f, kind="money": {"columns": [{"name": "Amount", "type": "money"}, {"name": "Rate", "type": "percent"}, {"name": "X", "type": kind, "formula": f}], "rows": [[500000, 9]]}      # noqa: E731
        self.assertEqual(R.tidy_sheet(loan("={Amount}*{Rate}*3"), 1, set())["rows"][0][2], 135000)
        for f in ("={Amount}*{Rate}*3/100", "={Amount}*({Rate} / 100)", "={Amount}*{Rate}*0.01", "={Amount}/(100)*{Rate}"):
            with self.assertRaises(R.ReportError, msg=f) as e:
                R.tidy_sheet(loan(f), 1, set())
            self.assertIn("9% is 0.09", str(e.exception))
        with self.assertRaises(R.ReportError):
            R.tidy_sheet(loan("={Amount}/{total of Amount}*100", "percent"), 1, set())
        for f in ("={Amount}/1000", "={Amount}*{Rate}/1000", "={Amount}/100"):            # no percent in it, or another number
            R.tidy_sheet(loan(f), 1, set())

    def test_a_percentage_is_never_guessed(self):
        rate = lambda v: R.tidy_sheet({"columns": [{"name": "Rate", "type": "percent"}], "rows": [[v]]}, 1, set())["rows"][0][0]      # noqa: E731
        for v, want in (("9%", .09), (9, .09), ("0.5%", .005), (0, 0), ("-0.4%", -.004), (None, None)):
            self.assertEqual(None if want is None else round(rate(v), 9), want, v)
        for v in (0.09, "0.09", -0.5):
            with self.assertRaises(R.ReportError, msg=v) as e:
                rate(v)
            self.assertIn("with its sign", str(e.exception))

    def test_totals_that_belong_together(self):
        cols = lambda **k: [{"name": "Q", "type": "number"}, {"name": "P", "type": "money"}, {"name": "Cost", "type": "money"}, {"name": "Value", "type": "money", "formula": "={Q}*{P}", **k},      # noqa: E731
                            {"name": "Profit", "type": "money", "formula": "={Value}-{Cost}", "total": True}]
        rows = [[2, 10, 15], [3, 20, 50]]
        self.assertEqual(R.tidy_sheet({"columns": cols(), "rows": rows}, 1, set())["total"], [None, None, 65, 80, 15])      # not the prices or quantities
        self.assertEqual(R.tidy_sheet({"columns": cols(total=False), "rows": rows}, 1, set())["total"], [None, None, 65, None, 15])

    def test_totals_nobody_mentioned(self):
        cols = [{"name": "Q", "type": "number"}, {"name": "P", "type": "money"}, {"name": "Value", "type": "money", "formula": "={Q}*{P}"}]
        total = lambda c, rows: R.tidy_sheet({"columns": c, "rows": rows}, 1, set())["total"]      # noqa: E731
        self.assertEqual(total(cols, [[2, 10], [3, 20]]), [None, None, 80])
        self.assertIsNone(total(cols, [[2, 10]]))                                           # one row needs no total
        self.assertIsNone(total([*cols[:2], {**cols[2], "total": False}], [[2, 10], [3, 20]]))      # it was said that there is none
        with self.assertRaises(R.ReportError) as e:
            total(cols, [])
        self.assertIn("has no rows", str(e.exception))

    def test_numbers(self):
        for v, want in (("1,24,350.75", 124350.75), ("₹ 1,500", 1500), ("(300)", -300), ("−5", -5), ("12.5%", 12.5), ("Rs. 20", 20), (None, None), ("-", None), (3, 3), ("1e3", 1000)):
            self.assertEqual(R.number(v, "x"), want, v)
        for v in ("abc", "12 apples", float("nan"), "1.2.3", [1]):
            with self.assertRaises(R.ReportError):
                R.number(v, "x")

    def test_bad_requests_say_what_is_wrong(self):
        for kw, word in (({"rows": [["INFY", 1]]}, "has 2 values"), ({"columns": ["A", "a"]}, "name of its own"), ({"columns": [{"name": "A", "formula": "={B}"}, {"name": "B", "formula": "={A}"}], "rows": []}, "circle"),
                         ({"rows": [["INFY", "many", 1, 1, None]]}, "is not a number"), ({"rows": [["INFY", 1, 1, 1, "14/3/25"]]}, "2026-12-20"), ({"chart": {"labels": "Stock", "values": ["Nope"]}}, "chart needs"),
                         ({"columns": [{"name": "A", "type": "percent", "formula": "={B}/2", "total": True}, {"name": "B", "type": "number"}], "rows": [[1]]}, "need a total")):
            with self.assertRaises(R.ReportError) as e:
                self.tidy(**{"chart": None, **kw})
            self.assertIn(word, str(e.exception))

    def test_rows_in_other_forms(self):
        full = [["INFY", 10, 1500, 1620, 999, 999, 999, 999, "2025-03-14"]]
        self.assertEqual(self.tidy(rows=full)["rows"][0][4], 15000)                       # a number typed into a formula column does not count
        self.assertEqual(self.tidy(rows=[{"stock": "INFY", "quantity": 10, "Average Price": 1500, "Price now": 1620}])["rows"][0][5], 16200)

    def test_the_check_notices(self):
        want = {("S", 5, 1): 10.0, ("S", 6, 1): None, ("S", 7, 1): 1.0, ("S", 8, 1): 2.0}
        cell = lambda r, v, **k: {"sheet": "S", "row": r, "col": 1, "value": v, "error": False, "text": str(v), **k}      # noqa: E731
        bad = R.compare(want, {"formulas": [cell(5, 10.0), cell(6, None, error=True, text="#DIV/0!"), cell(7, 1.5)]})
        self.assertEqual(len(bad), 3)
        self.assertEqual(R.compare({("S", 5, 1): 1.0}, {"formulas": [cell(5, 1.0)]}), [])
        self.assertTrue(R.compare({}, {"error": "x"}))


class Files(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        real = R.DIR, R.office
        self.addCleanup(lambda: (setattr(R, "DIR", real[0]), setattr(R, "office", real[1])))
        R.DIR, self.opened = t.name, []
        if not OFFICE:
            R.office = lambda *a, **k: {"away": "Excel is not installed"}

    def make(self, **kw):
        return R.tool({"title": "Made-up holdings", **kw}, self.opened.append)

    def test_excel(self):
        text, failed = self.make(sheets=[SHEET])
        self.assertFalse(failed, text)
        self.assertEqual([os.path.basename(p) for p in self.opened], ["Made-up holdings.xlsx"])
        self.assertIn(f"Invested {INVESTED:,.2f}", text)
        self.assertIn("formulas agree with a second calculation" if OFFICE else "Excel is not installed", text)
        from openpyxl import load_workbook
        ws = load_workbook(self.opened[0])["Holdings"]
        self.assertEqual((ws["E5"].value, ws["G5"].value, ws["E9"].value, ws["H9"].value), ("=B5*C5", "=F5-E5", "=SUM(E5:E8)", "=G9/E9"))
        self.assertEqual((ws["A8"].data_type, ws["A8"].value[:10], ws["A8"].hyperlink), ("s", "=HYPERLINK", None))          # words from a web page stay words
        self.make(sheets=[SHEET], open=False)
        self.assertEqual((len(self.opened), sorted(os.listdir(R.DIR))), (1, ["Made-up holdings (2).xlsx", "Made-up holdings.xlsx"]))

    def test_word(self):
        text, failed = self.make(markdown=DOC)
        self.assertFalse(failed, text)
        with zipfile.ZipFile(self.opened[0]) as z:
            self.assertIsNone(z.testzip())
            parts = {n: z.read(n).decode() for n in z.namelist()}
        for n, t in parts.items():
            minidom.parseString(t)
        d = parts["word/document.xml"]
        self.assertEqual((d.count("<w:tbl>"), d.count('w:val="Heading2"'), d.count("<w:hyperlink")), (1, 2, 1))
        self.assertIn("&lt;b&gt;tag&lt;/b&gt;", d)
        self.assertIn("https://example.com/a?b=1&amp;c=2", parts["word/_rels/document.xml.rels"])
        self.assertEqual(parts["word/numbering.xml"].count("<w:num "), 3)                   # bullets, and two numbered lists that each start at one

    def test_refused(self):
        for a in ({"title": ""}, {"title": "x"}, {"title": "x", "sheets": [{}]}, {"title": "x", "sheets": "x"}, {"title": "x", "markdown": "  "}):
            text, failed = R.tool(a, self.opened.append)
            self.assertTrue(failed and "Nothing was made" in text, a)
        self.assertEqual((self.opened, os.listdir(R.DIR)), ([], []))

    def test_names(self):
        for title, want in (("../../x: a?b", "x a b.xlsx"), ("CON", "Report CON.xlsx"), ("...", "Report.xlsx")):
            p = R.free_path(title, ".xlsx")
            self.assertEqual((os.path.dirname(p), os.path.basename(p)), (R.DIR, want))

    @unittest.skipUnless(OFFICE, "only with --office")
    def test_the_real_programs(self):
        keep = os.environ.get("REPORTS_KEEP") or R.DIR
        os.makedirs(keep, exist_ok=True)
        x, w, got = os.path.join(keep, "holdings.xlsx"), os.path.join(keep, "report.docx"), {}
        taken = set()
        sheets = [R.tidy_sheet(SHEET, 1, taken), R.tidy_sheet({"name": "Large", "currency": "INR", "columns": [{"name": "Day", "type": "date"}, {"name": "Close", "type": "money", "currency": "USD"}, {"name": "Crore", "type": "money"}],
                                                              "rows": [[f"2026-01-{d:02}", 100 + d, 1.25e7 * d] for d in range(1, 29)], "chart": {"type": "line", "labels": "Day", "values": ["Close"]}}, 2, taken),
                  R.tidy_sheet(Rules.SHARE, 4, taken), R.tidy_sheet({"name": "Broken", "columns": ["A", {"name": "B", "type": "number"}, {"name": "C", "formula": "={B}/0"}], "rows": [["x", 1]]}, 3, taken)]
        R.build_excel(x, "Made-up holdings", sheets)
        made = R.build_word(w, "Made-up portfolio report", DOC)
        jobs = [threading.Thread(target=lambda p=p: got.__setitem__(p, R.office(p, p.rsplit(".", 1)[0] + ".pdf"))) for p in (x, w)]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        self.assertNotIn("error", got[x], got[x])
        bad = R.compare(R.expected(sheets), got[x])
        self.assertEqual(len(bad), 1, bad)                            # only the division by zero that was put in on purpose
        self.assertIn("Broken, row 5", bad[0])
        self.assertEqual((got[x]["sheets"], got[x]["charts"]), (4, 2))
        self.assertEqual((got[w].get("tables"), got[w].get("error")), (made["tables"], None), got[w])
        print("\n", json.dumps({k: v for k, v in got[w].items()}), "| formulas", len(got[x]["formulas"]))


if __name__ == "__main__":
    unittest.main(verbosity=1, argv=[a for a in sys.argv if a != "--office"])
