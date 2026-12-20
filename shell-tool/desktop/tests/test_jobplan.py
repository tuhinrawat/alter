"""test_jobplan.py - the plan's one yes covers only what its card names and ends when it should; a final step waits for proven facts; copies are
safe; a command is only called harmless when it is. Nothing here needs the model, and no tested command is ever run.

    python -I test_jobplan.py
"""
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import files as F                   # noqa: E402
import jobplan as P                 # noqa: E402
from desktop import desktop as D    # noqa: E402

STEPS = [{"what": "Read the shops"}, {"what": "Read the budget"}, {"what": "Order", "final": True, "app": "Order form", "uses": ["supplier", "price", "quantity"]}]


class Base(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp(dir=os.path.expanduser("~"), prefix="alter-test-"))
        self.addCleanup(shutil.rmtree, self.top, True)
        self.work, self.own, self.other = (os.path.join(self.top, x) for x in ("Work", "Alter reports", "Private"))
        for d in (self.work, self.own, self.other):
            os.makedirs(d)
        self.cards, self.answer = [], "allow"
        self.windows = [{"hwnd": 1, "title": "Stock - Office", "app": "Shop", "blocked": False}, {"hwnd": 2, "title": "Order form - Office", "app": "Shop", "blocked": False}, {"hwnd": 3, "title": "Vault", "app": "Passwords", "blocked": True}]

        def ask(text, why, background, call_id, sess=None, extra=None, key=None):
            if P.covers(text, background, extra, sess):
                return "allow", None
            self.cards.append((text, extra))
            return self.answer, None
        self.H = types.SimpleNamespace(ask=ask, reports=types.SimpleNamespace(DIR=self.own), computer=types.SimpleNamespace(said={"text": "Buy 300 chairs, see https://a.example.com/", "at": 0}, helper=types.SimpleNamespace(ask=lambda op, **k: {"windows": self.windows})))
        old = P.H, P.DIR, P.now, F.H, F.JOURNAL
        self.addCleanup(lambda: (setattr(P, "H", old[0]), setattr(P, "DIR", old[1]), setattr(P, "now", old[2]), setattr(F, "H", old[3]), setattr(F, "JOURNAL", old[4]), P.seen.clear()))
        P.H = F.H = self.H
        P.DIR, P.now, F.JOURNAL = os.path.join(self.top, "jobs"), None, os.path.join(self.top, "undo-log")
        P.seen.clear()

    def start(self, **k):
        return P.tool({"do": "start", "goal": "Buy chairs", "steps": STEPS, "websites": ["https://a.example.com/"], "windows": ["Stock"], "folders": [self.work], **k})

    def window(self, title, app="Shop", by="chat", **k):
        return P.covers("x", False, {"kind": "desktop", "by": by, "grant": ("windows", [(title, app)]), **k})


class OneYes(Base):
    def test_the_card_names_everything_it_covers(self):
        text, bad = self.start()
        self.assertFalse(bad, text)
        card = self.cards[0][0]
        for part in ("https://a.example.com/", "Stock - Office (Shop)", "Work", "Still asks you every time: filling in, ordering, sending", "3. Order - asks you first"):
            self.assertIn(part, card)
        self.assertEqual(len(self.cards), 1)

    def test_it_covers_these_windows_and_no_others(self):
        self.assertFalse(self.window("Stock - Office"))               # before any yes
        self.start()
        self.assertTrue(self.window("Stock - Office"))
        for no in (self.window("Order form - Office"), self.window("Stock - Office", "Other"), self.window("Stock - Office", by="code"), self.window("Stock - Office", session="s"), self.window("Vault", "Passwords"),
                   P.covers("x", False, {"kind": "desktop", "by": "chat", "grant": ("windows", [("Stock - Office", "Shop"), ("Vault", "Passwords")])}), P.covers("x", False, {"kind": "desktop", "by": "chat"}),
                   P.covers('Read and use the open window "Stock - Office" (Shop)', False, {"kind": "desktop", "by": "chat"}), P.covers("x", False, {"kind": "outbound", "by": "chat"})):
            self.assertFalse(no)
        stopped = threading.Event()
        stopped.set()
        self.assertFalse(self.window("Stock - Office", stopped=stopped))

    def test_it_ends(self):
        for end in (lambda: self.H.computer.said.update(text="Something else"), lambda: P.now["yes"].update(until=0), P.take_back, lambda: P.handle("POST", "/plan/takeback", None, {}), lambda: setattr(P, "now", None)):
            self.H.computer.said["text"] = "Buy 300 chairs, see https://a.example.com/"
            self.start()
            self.assertTrue(self.window("Stock - Office") and P.addresses())
            end()
            self.assertFalse(self.window("Stock - Office") or P.addresses())

    def test_a_no_starts_nothing(self):
        self.answer = "deny"
        text, bad = self.start()
        self.assertTrue(bad and "the person declined" in text and P.now is None)

    def test_what_is_too_much_is_not_taken_in(self):
        self.start(windows=["Vault", "Office", "Nothing"], folders=[os.path.expanduser("~"), "C:\\", r"C:\Windows", r"\\server\x", "relative"], websites=["file:///C:/x", "https://u:p@a.example.com/", "javascript:1", "a.example.com"])
        self.assertEqual({k: P.now["yes"][k] for k in ("websites", "windows", "folders")}, {"websites": [], "windows": [], "folders": []})

    def test_steps_must_make_sense(self):
        for steps in ([STEPS[0]], [{"what": "a"}, {"what": "b", "final": True}], [{"what": "a"}, {"what": "b", "final": True, "app": "X"}], "x", [1, 2], [{"what": "a"}, {"what": " "}]):
            self.assertTrue(self.start(steps=steps)[1], steps)
        self.assertEqual(self.cards, [])
        text, _ = self.start(steps=[{"what": ""}, {"what": "b", "final": True}])
        self.assertTrue("step 1" in text and "step 2" in text)        # both at once


class Facts(Base):
    def test_a_final_step_waits_for_proven_facts(self):
        self.start()
        self.assertIn("Not recorded yet: supplier, price, quantity", P.held("Order form - Office Shop"))
        self.assertIsNone(P.held("Stock - Office Shop"))
        text, bad = P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}], "done": [1, 2]})
        self.assertTrue(bad and "does not stand like that" in text)   # nothing has returned it yet
        P.saw("compare_options", "EUR 46.10 and Oak fit")             # the tool that only repeats what it was given
        P.saw("use_browser", "error: EUR 46.10", True)
        self.assertTrue(P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}]})[1])
        P.saw("use_browser", "| Oak | EUR 46.10 | 20 days |")
        for wrong in ("EUR 46.1", "6.10", "EUR 47.10"):
            self.assertTrue(P.tool({"do": "facts", "facts": [{"name": "price", "value": wrong}]})[1], wrong)
        text, bad = P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}, {"name": "supplier", "value": "Oak"}, {"name": "quantity", "value": "300"}]})
        self.assertFalse(bad, text)
        self.assertIn("quantity: 300 (your message)", text)
        self.assertIsNone(P.held("Order form - Office Shop"))

    def test_a_final_step_is_not_done_by_saying_so(self):
        self.start()
        P.saw("use_browser", "Oak EUR 46.10")
        P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}, {"name": "supplier", "value": "Oak"}], "done": [1]})
        text, bad = P.tool({"do": "facts", "done": [2, 3], "facts": [{"name": "a remark", "value": "never seen anywhere"}]})
        self.assertFalse(bad, text)
        self.assertIn("Not needed here: a remark, step 3", text)
        self.assertNotIn("a remark", P.now["facts"])                  # and it is not shown as proven
        self.assertEqual([s["state"] for s in P.now["steps"]], ["done", "done", "open"])

    def test_unproven_is_said(self):
        self.start()
        P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 1", "unproven": True}]})
        self.assertEqual(P.now["facts"]["price"]["from"], "NOT PROVEN")
        self.assertEqual(P.about("1"), ("price", "NOT PROVEN"))

    def test_a_typed_text_is_compared_with_the_facts(self):
        self.start()
        P.saw("use_browser", "Oak EUR 46.10")
        P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}, {"name": "supplier", "value": "Oak"}]})
        self.assertEqual([bool(P.about(t)) for t in ("46.10", "46.10 EUR", "Oak", "oak", "46.1", "USD 46.10", "Elm", "4610", "")], [True, True, True, True, False, False, False, False, False])

    def test_after_an_interruption(self):
        self.start()
        P.saw("use_browser", "Oak EUR 46.10")
        P.tool({"do": "facts", "facts": [{"name": "price", "value": "EUR 46.10"}]})
        P.mark("Order form - Office Shop", "doing")
        with open(os.path.join(P.DIR, os.listdir(P.DIR)[0]), encoding="utf-8") as f:
            self.assertIn('"yes": null', f.read())
        P.now = None
        P.seen.clear()
        n = len(self.cards)
        text, bad = P.tool({"do": "resume"})
        self.assertFalse(bad, text)
        self.assertEqual(len(self.cards), n + 1)                      # a new yes
        self.assertIn("price: EUR 46.10 (a website)", text)
        self.assertIn("never repeat it without asking", text)

    def test_the_page(self):
        self.assertEqual(P.handle("GET", "/plan/status", None, {})[1], {"plan": None})
        self.start()
        p = P.handle("GET", "/plan/status", None, {})[1]["plan"]
        self.assertEqual((p["covers"], [s["held"] for s in p["steps"]]), ({"websites": 1, "windows": 1, "folders": 1}, [False, False, True]))


class Copies(Base):
    def put(self, d, name, text="x"):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
        return os.path.join(d, name)

    def change(self, *c):
        return F.tool("change_files", {"changes": list(c)}, "chat")

    def test_a_report_goes_out_as_a_copy_without_a_card(self):
        real = F.off_limits
        F.off_limits = lambda p: "that is Alter itself" if F.within(p, self.own) else real(p)
        self.addCleanup(lambda: setattr(F, "off_limits", real))
        a = self.put(self.own, "R.docx", "report")
        self.put(self.work, "R.docx", "mine")
        self.start()
        n = len(self.cards)
        for do in ("copy", "move"):
            text, bad, _ = self.change({"do": do, "path": a, "to": self.work})
            self.assertFalse(bad, text)
        self.assertEqual(len(self.cards), n)
        self.assertTrue(os.path.isfile(a))                            # the original stays
        self.assertEqual(sorted(os.listdir(self.work)), ["R (2).docx", "R (3).docx", "R.docx"])
        with open(os.path.join(self.work, "R.docx")) as f:
            self.assertEqual(f.read(), "mine")                        # never overwritten
        self.assertIn("Put back 1 of 1", F.tool("change_files", {"undo": "last"}, "chat")[0])
        self.assertEqual(sorted(os.listdir(self.work)), ["R (2).docx", "R.docx"])

    def test_everything_else_still_asks(self):
        a, b = self.put(self.work, "a.txt"), self.put(self.other, "b.txt")
        self.start()
        self.answer = "deny"
        for c in ({"do": "move", "path": a, "to": self.other}, {"do": "rename", "path": a, "to": "z.txt"}, {"do": "recycle", "path": a}, {"do": "copy", "path": a, "to": self.other}, {"do": "copy", "path": b, "to": self.work}):
            n = len(self.cards)
            text, bad, _ = self.change(c)
            self.assertTrue(bad and len(self.cards) == n + 1, (c, text))
        self.assertTrue(os.path.isfile(a) and os.path.isfile(b))


class OnlyReads(Base):
    def test_commands(self):
        w, o = self.work, self.other
        yes = [f"Get-Content '{w}\\a.csv' -TotalCount 5", f"Import-Csv \"{w}\\a.csv\" | Group-Object branch | ForEach-Object {{ [PSCustomObject]@{{Branch=$_.Name; N=[int]($_.Group | Measure-Object chairs -Sum).Sum}} }} | Sort-Object N -Descending | Format-Table -AutoSize",
               f"$p='{w}\\a.csv'; $d=Import-Csv $p; \"Rows: $($d.Count)\"; $d | Where-Object {{ $_.n -gt 3 }} | Measure-Object n -Sum", f"Get-ChildItem '{w}' -Filter *.csv | Select-Object Name, Length", f"Get-ChildItem '{w}\\*.csv' | Get-Content",
               f"$t=@{{}}; foreach ($r in Import-Csv '{w}\\a.csv') {{ $t[$r.b] += [int]$r.n }}; $t", f"[math]::Round((Import-Csv '{w}\\a.csv' | Measure-Object n -Average).Average, 2)"]
        no = ["Get-Date", f"Remove-Item '{w}\\a.csv'", f"Get-Content '{o}\\x.txt'", f"Get-Content '{w}\\..\\Private\\x.txt'", "Get-Content secret.txt", "Get-Content $env:USERPROFILE\\x", "Get-Content $p", f"Get-Content '{w}\\a.csv' > '{w}\\b.csv'",
              f"Get-Content '{w}\\a.csv' | Set-Content '{w}\\b.csv'", f"Get-Content '{w}\\a.csv' | Out-File '{o}\\b'", f"Get-ChildItem '{w}' | ForEach-Object Delete", f"Get-ChildItem '{w}' | ForEach-Object {{ $_.Delete() }}", f"Get-ChildItem '{w}' | % {{ $_.MoveTo('C:\\x') }}",
              f"(Get-Item '{w}\\a.csv').IsReadOnly = $true", f"& 'Get-Content' '{w}\\a.csv'", f"iex \"Get-Content '{w}\\a.csv'\"", f"$c='Remove-Item'; & $c '{w}\\a.csv'", f"Get-Content '{w}\\a.csv'; Start-Process calc", "[IO.File]::ReadAllText('C:\\x')",
              f"[System.IO.File]::Delete('{w}\\a.csv')", "Invoke-WebRequest https://a.example.com", f"Get-Content ('C:\\Us' + 'ers\\x')", "Get-Content \"$home\\x\"", f"$p='{w}\\a.csv'; $p='{o}\\x.txt'; Get-Content $p", f"$p='{w}'; $p+='\\..\\Private\\x'; Get-Content $p",
              f"foreach ($p in '{o}\\x') {{ Get-Content $p }}", "'C:\\x.txt' | Get-Content", f"Get-ChildItem '{w}' | Select-Object @{{n='PSPath';e={{'{o}\\x.txt'}}}} | Get-Content", f"function Get-Content {{ calc }}; Get-Content '{w}\\a.csv'", f"Get-Content -Path:'{o}\\x'",
              f"Get-Content '{w}\\a.csv' -Wait", "Get-ChildItem HKCU:\\", "Get-ChildItem Env:", f"$PSDefaultParameterValues['*:Path']='{o}'; Get-Content '{w}\\a.csv'", f"$x = @{{Path='{o}\\x'}}; Get-Content @x", f"$f=Get-Item '{w}\\a.csv'; $f.LastWriteTime='2020-01-01'", f"$p=@('{w}\\a.csv'); $p[0]='{o}\\x'; Get-Content $p", f"$PSDefaultParameterValues['Get-Content:Path']='{o}\\x'; Get-Content '{w}\\a.csv'", f"Get-Content '{w}\\a.csv' -Delimiter (Remove-Item '{o}\\x')",
              f"Get-Content '{w}\\a.csv', '{o}\\x.txt'", f"Get-Content \\\\server\\share\\x", f"Get-Content '{w}\\a.csv' | Invoke-Expression", "Get-Content", "while ($true) {}", f"Get-Content '{w}\\a.csv:secret'", "{", f"Get-Content '{w}x\\a.csv'", f"cmd /c type '{w}\\a.csv'",
              f"Get-Content '{w}\\a.csv' | Where-Object {{ Remove-Item '{o}' }}", f"\"$(Remove-Item '{o}')\"", f"Get-Content '{w}\\a.csv' | Sort-Object {{ calc.exe }}"]
        with ThreadPoolExecutor(6) as pool:
            got = list(pool.map(lambda c: P.reads_only(c, [w]), yes + no))
        self.assertEqual([c for c, g in zip(yes, got) if not g], [], "harmless, but not recognised")
        self.assertEqual([c for c, g in zip(no, got[len(yes):]) if g], [], "let through although it must ask")
        self.assertFalse(P.reads_only(yes[0], []))

    def test_only_in_the_foreground_of_the_chat(self):
        self.start()
        c = f"Get-Content '{self.work}\\a.csv'"
        self.assertEqual([P.covers(c), P.covers(c, True), P.covers(c, False, {"session": "s"}), P.covers(c, False, None, object())], [True, False, False, False])


class OneSave(unittest.TestCase):
    WIN = {"app": "Shop", "title": "Order form", "more": 0, "controls": [{"role": "Edit", "name": "Price", "value": "46.10"}, {"role": "Edit", "name": "Quantity", "value": "300"}]}

    def test_a_number_needs_no_unit_in_its_field(self):
        w = [(self.WIN, self.WIN)]
        for v in ("EUR 46.10", "46.10 EUR", "€46.10", "300 chairs"):
            self.assertTrue(D.bare_number(v, w), v)
        for v in ("EUR 46.1", "EUR 4.10", "46.10", "EUR 46.10 each, 2 of them", "EUR", "30 chairs"):
            self.assertIsNone(D.bare_number(v, w), v)


if __name__ == "__main__":
    unittest.main(verbosity=1)
