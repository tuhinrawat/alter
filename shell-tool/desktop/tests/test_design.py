"""Design mode: the guide and templates, the review and its limits, small edits, and the switch. No model and no browser, except the last class."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), *up) for up in (("..", "..", ".."), ("..", ".."), ("..", "..", "pylib"))]
import design as X  # noqa: E402
import mockup_browser as B  # noqa: E402
import pages as P  # noqa: E402

PAGE = '<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"><title>T</title></head><body><h1>Fresh bread</h1><button>Order now</button></body></html>'


def seen(problems=(), text="Fresh bread Order now", **more):
    v = {"problems": [{"kind": "contrast", "text": x, "at": 'p "Order now"'} for x in problems], "text": text, "height": 900, "blocked": [], "script_errors": [], **more}
    return {"desktop": v, "phone": v, "shots": [{"view": "desktop", "part": 1, "of": 1, "jpeg": "AAAA"}, {"view": "phone", "part": 1, "of": 1, "jpeg": "BBBB"}]}


def says(*problems, score=6):
    return {"content": json.dumps({"pictures": ["A page."], "score": score, "problems": [{"severity": s, "words": w, "problem": "It is cramped.", "fix": "Add space."} for s, w in problems]})}


class Base(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.TemporaryDirectory()
        self.addCleanup(self.top.cleanup)
        for target, name, value in ((P, "DIR", self.top.name), (X, "FILE", os.path.join(self.top.name, "design-mode.json"))):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        X.requests.clear(), X.designs.clear(), P.shown.clear()


class Guide(Base):
    def test_each_kind_has_its_template_and_starts_designing(self):
        for kind in X.KINDS:
            text, failed = X.guide({"kind": kind}, "k " + kind)
            self.assertFalse(failed)
            self.assertIn("# Alter design guide", text)
            self.assertIn("</html>", text)
            self.assertTrue(X.wanted("k " + kind, "x.html"))
        self.assertTrue(X.guide({"kind": "poem"}, "k")[1])
        self.assertFalse(X.wanted("k", "x.html"))

    def test_templates_need_nothing_from_outside(self):
        for kind in X.KINDS:
            with open(os.path.join(X.FOLDER, "templates", kind + ".html"), encoding="utf-8") as f:
                t = f.read()
            self.assertNotRegex(t, r"https?://|@import|<link")
            self.assertRegex(t, r'<html lang="en">')


class Review(Base):
    def go(self, look, model=None, key="k", html=PAGE):
        with patch.object(B, "installed_look", return_value=look), patch("desktop.desktop.chat", side_effect=model if isinstance(model, Exception) else None, return_value=model) as chat:
            return X.review(html, "p.html", "Bakery", key, "a bakery page"), chat

    def test_a_good_page_passes(self):
        text, chat = self.go(seen(), says(score=9))
        self.assertIn("PASSED", text)
        self.assertEqual(X.owed("k"), "")
        self.assertEqual([sum(p["type"] == "image_url" for p in c[0][0][1]["content"]) for c in chat.call_args_list], [1, 1])      # one look for each screen

    def test_problems_are_listed_and_owed_twice_at_most(self):
        text, _ = self.go(seen(["text contrast is 2.1:1"]), says(("high", "Order now"), ("low", "Fresh bread")))
        self.assertIn("everywhere: text contrast is 2.1:1", text)
        self.assertIn("It is cramped. Fix: Add space.", text)
        self.assertEqual(text.count("\n1.") + text.count("\n2.") + text.count("\n3.") + text.count("\n4."), 3)            # measured, computer, phone; the small ones are left out
        self.assertIn("contrast", X.owed("k"))
        self.assertTrue(X.owed("k"))
        self.assertEqual(X.owed("k"), "")

    def test_a_remark_about_words_that_are_not_there_is_dropped(self):
        self.assertIn("PASSED", self.go(seen(), says(("high", "Contact our team"), ("high", "")))[0])

    def test_the_last_round_tells_only_what_is_serious_and_it_ends(self):
        self.assertIn("FIX THESE", self.go(seen(), says(("medium", "Order now")))[0])
        self.assertEqual(X.owed("k"), "")                                                             # an opinion does not hold up the end
        self.assertIn("FIX THESE", self.go(seen(), says(("medium", "Order now")))[0])
        text, _ = self.go(seen(), says(("high", "Order now"), ("medium", "Fresh bread")))
        self.assertNotIn("Fresh bread", text)
        self.assertIn("last review", text)
        self.assertEqual(X.owed("k"), "")
        text, chat = self.go(seen(), says(("high", "Order now")))
        self.assertIn("was not looked at", text)
        chat.assert_not_called()

    def test_without_browser_or_model(self):
        self.assertIn("unavailable", self.go(None, says())[0])
        self.assertEqual(X.owed("k"), "")
        self.assertIn("measured only", self.go(seen(["cut"]), OSError("no model"))[0])

    def test_a_new_request_starts_again(self):
        for _ in range(3):
            self.go(seen(), says(("high", "Order now")))
        X.begin("k")
        self.assertIn("DESIGN REVIEW 1", self.go(seen(), says())[0])


class Pages(Base):
    def test_only_designs_are_reviewed_and_they_stay_designs(self):
        with patch.object(X, "review", return_value="DESIGN REVIEW 1") as review:
            self.assertNotIn("DESIGN", P.tool({"title": "Bread", "html": PAGE}, key="a")[0])
            X.guide({"kind": "website"}, "a")
            self.assertIn("DESIGN REVIEW 1", P.tool({"title": "Bread", "html": PAGE}, key="a", asked="bread")[0])
            self.assertEqual(review.call_args[0][4], "bread")
            X.designs.add(os.path.normcase(P.shown[0]["path"]))
            self.assertIn("DESIGN REVIEW 1", P.tool({"title": "Bread", "html": PAGE}, key="later")[0])

    def test_edits_change_the_page_and_keep_the_old_one(self):
        P.tool({"title": "Bread", "html": PAGE})
        text, failed = P.tool({"title": "Bread", "edits": [{"old": "Order now", "new": "Order bread"}, {"old": "Fresh bread", "new": "Bread by 7"}]})
        self.assertFalse(failed, text)
        with open(os.path.join(P.DIR, "bread.html"), encoding="utf-8") as f:
            self.assertIn("<h1>Bread by 7</h1><button>Order bread</button>", f.read())
        self.assertTrue(os.path.isfile(os.path.join(P.DIR, "bread.v1.html")))

    def test_a_wrong_edit_changes_nothing(self):
        P.tool({"title": "Bread", "html": PAGE})
        for edits in ([{"old": "Order now", "new": "x"}, {"old": "missing", "new": "y"}], [{"old": "<", "new": ""}], [{"old": "", "new": ""}], "x"):
            text, failed = P.tool({"title": "Bread", "edits": edits})
            self.assertTrue(failed, text)
        with open(os.path.join(P.DIR, "bread.html"), encoding="utf-8") as f:
            self.assertEqual(f.read(), PAGE)
        self.assertTrue(P.tool({"title": "Nothing", "edits": [{"old": "a", "new": "b"}]})[1])

    def test_edits_never_touch_a_file_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            mine = os.path.join(d, "index.html")
            with open(mine, "w", encoding="utf-8") as f:
                f.write(PAGE)
            self.assertTrue(P.tool({"title": "Mine", "path": mine, "edits": [{"old": "Order now", "new": "x"}]}, by="code")[1])
            with open(mine, encoding="utf-8") as f:
                self.assertEqual(f.read(), PAGE)

    def test_files_of_the_page_are_put_inside_and_no_others(self):
        with tempfile.TemporaryDirectory() as d:
            site = os.path.join(d, "site")
            os.mkdir(site)
            for name, text in (("site/a.css", "h1{color:red}"), ("site/a.js", "let a=1"), ("secret.css", "SECRET")):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text)
            out = X.inline('<link rel="stylesheet" href="./a.css"><link rel="stylesheet" href="../secret.css"><link rel="stylesheet" href="https://x.example/b.css"><script src="a.js"></script>', site)
        self.assertIn("<style>h1{color:red}</style>", out)
        self.assertIn("<script>let a=1</script>", out)
        self.assertNotIn("SECRET", out)
        self.assertIn("https://x.example/b.css", out)


class Switch(Base):
    def test_on_and_off(self):
        self.assertFalse(X.on())
        self.assertEqual(X.handle("POST", "/design/set", None, {"on": True})[1], {"on": True})
        self.assertTrue(X.wanted("any", "x.html"))
        self.assertTrue(X.handle("GET", "/design/state", None, {})[1]["on"])
        self.assertEqual(X.handle("POST", "/design/set", None, {"on": "yes"})[0], 400)
        X.set_on(False)
        self.assertFalse(X.wanted("any", "x.html"))


@unittest.skipUnless(B.browser_python(), "the mockup browser is not installed")
class Browser(Base):
    def test_it_finds_what_is_wrong(self):
        bad = ('<html><head><link rel="stylesheet" href="https://cdn.example.com/x.css"></head><body style="background:#fff"><p style="color:#bbb">Pale words</p><p style="font-size:8px">Tiny words</p>'
               '<div style="width:1600px">Wide words</div><button style="height:20px">Go</button><input><script>nope()</script></body></html>')
        r = B.installed_look(bad)
        kinds = {p["kind"] for p in r["phone"]["problems"]}
        self.assertLessEqual({"contrast", "small_text", "overflow", "small_target", "label", "structure"}, kinds)
        self.assertTrue(r["phone"]["script_errors"] and r["phone"]["blocked"])

    def test_an_icon_without_a_size_is_found(self):
        icon = '<li style="display:flex"><svg viewBox="0 0 24 24"{}><circle cx="12" cy="12" r="9"/></svg>Tea included</li>'
        for size, wrong in (("", True), (' width="20" height="20"', False)):
            r = B.installed_look(PAGE.replace("<button>", "<ul>" + icon.format(size) + "</ul><button>"))
            self.assertEqual("icon" in {p["kind"] for p in r["desktop"]["problems"]}, wrong)

    def test_the_templates_are_clean(self):
        for kind in X.KINDS:
            with open(os.path.join(X.FOLDER, "templates", kind + ".html"), encoding="utf-8") as f:
                self.assertEqual(X.measured(B.installed_look(f.read())), [], kind)


if __name__ == "__main__":
    unittest.main()
