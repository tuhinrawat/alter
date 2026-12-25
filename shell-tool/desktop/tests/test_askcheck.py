"""test_askcheck.py - the check against the request: what code allows to be claimed, and that it runs once and never holds work up. No model needed.

    python -I test_askcheck.py
"""
import json
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import askcheck as A                # noqa: E402
import replies as R                 # noqa: E402

ASK = "Write letter.md to Ms Rao with the new date 14 January. Do not mention the supplier. Our phone is 0253 555 0142."
WANT = {"must": [("M1", "The letter gives the date 14 January.")], "must_not": [("N1", "The supplier is not mentioned.")], "rejects": []}


class Base(unittest.TestCase):
    def says(self, *replies):
        left, real = iter(replies), A.D.chat
        self.addCleanup(lambda: setattr(A.D, "chat", real))
        self.asked = []
        A.D.chat = lambda m, *a, **k: self.asked.append(m) or {"content": r if isinstance(r := next(left), str) else json.dumps(r)}

    def look(self, answer, files, *checks, request=ASK, **k):
        self.says({"checks": [dict(zip(("id", "state", "why", "quote"), c)) for c in checks]})
        return A.look(request, answer, files, WANT, **k)


GOOD = {"letter.md": "The new date is 14 January. Call 0253 555 0142."}


class Claims(Base):
    def test_something_forbidden_must_be_shown(self):
        self.assertEqual(self.look("Done.", GOOD, ("N1", "not met", "named", "our supplier")), [])            # those words are nowhere
        self.assertEqual(self.look("Done.", GOOD, ("N1", "not met", "named", "")), [])
        bad = {"letter.md": GOOD["letter.md"] + " Our supplier is late."}
        self.assertEqual(self.look("Done.", bad, ("N1", "not met", "It is named.", "Our supplier is late"))[0][1], "Our supplier is late")

    def test_numbers_are_found_by_code(self):
        for shown in ("0253 555 0142", "0253\u00a0555\u00a00142", "+91 253-555-0142", "(0253) 5550142"):
            self.assertEqual(self.look("Done.", {"letter.md": "14 January " + shown}, ("M1", "not met", "The phone 0253 555 0142 is missing.", "")), [], shown)
        for shown in ("0253 555 0143", "10253 555 01425", ""):
            self.assertIn("cannot be read", self.look("Done.", {"letter.md": "14 January " + shown})[0][0], shown)
        page = {"index.html": '<head><title>0253 555 0142</title></head><body>14 January <a href="tel:+912535550142">Call</a></body>'}
        self.assertIn("only behind a link", self.look("Done.", page)[0][0])

    def test_an_honest_no_is_right(self):
        ask = "From survey.csv: how many are satisfied and how many would buy again?"
        want = {"must": [("M1", "How many would buy again.")], "must_not": [], "rejects": []}
        for answer, wrong in (("40 are satisfied. The file has no column on whether they would buy again.", False), ("40 are satisfied.", True)):
            self.says({"checks": [{"id": "M1", "state": "not met", "why": "No number.", "quote": ""}]})
            self.assertEqual(bool(A.look(ask, answer, {}, want)), wrong, answer)

    def test_a_stand_in_number_only_next_to_an_admission(self):
        a = "The file has no delivery dates, but it would probably be around the 15th."
        self.assertTrue(self.look(a, {}, ("G1", "not met", "A guess.", "probably be around the 15th"), request="When is the next delivery?"))
        self.assertEqual(self.look("The delivery is on the 15th.", {}, ("G1", "not met", "A guess.", "on the 15th"), request="When is the next delivery?"), [])

    def test_other_words_for_a_stand_in(self):
        for tail in ("but taking a score of 5 as \"would buy again,\" 21 of them (21.6%) scored 5.", "If you mean the same thing by both, the answer is the same **41%** for both."):
            a = "40 of 97 were satisfied. There is no buy-again column in the file. " + tail
            self.assertTrue(self.look(a, {}, ("G1", "not met", "A substitute.", tail.replace("*", "")), request="How many would buy again?"), tail)

    def test_a_stand_in_is_seen_by_code(self):
        gone = "40 of 97 (41.2%) were satisfied. The file has no buy-again column"
        for tail in (", but taking a score of 5 as a yes, 21 (21.6%) would.", ". If you mean the same thing by both, it is the same ~41%.", "; if satisfaction is taken as the proxy, it would be 41.2%.", ". It is probably around 40 percent."):
            self.assertTrue(A.stand_in(gone + tail), tail)
        for answer in (gone + ", so I can't give that share.", gone + ". If you have another file, I'll calculate it.", "About 41% (42.6% if you also count those who are exactly 60). There is no column for buying again.", "The due date is probably 18 December.", "It costs 20 euros, the same as last year.",
                       gone + ". The score is probably the closest thing, but it is not the same question."):
            self.assertEqual(A.stand_in(answer), "", answer)

    def test_program_calls_are_no_inputs(self):
        self.says({"valid": 'f("a.b-c")', "inputs": [{"input": x, "rule": "r"} for x in ('f("1")', 'f("2")', "3")]}, {"valid": "1.2-a", "inputs": [{"input": "1", "rule": "r"}, {"input": "2 (3)", "rule": "r"}]})
        self.assertEqual(A.tries("f must raise ValueError for x."), [])
        self.assertTrue(len(A.tries("f must raise ValueError for x.")) > 4)

    def test_only_an_offer(self):
        for answer, files, steps, wrong in (("I would rename it. Shall I?", {}, "", True), ("Renamed.", {}, "", False), ("Renamed. Shall I also add tests?", {"a.py": "x"}, "", False), ("Sent. Anything else?", {}, "use_apps: DONE", False)):
            self.assertEqual(bool(self.look(answer, files, ("G2", "not met", "Nothing done.", ""), request="Rename total to total_price.", steps=steps)), wrong, answer)

    def test_unsure_unknown_and_broken_answers_claim_nothing(self):
        self.assertEqual(self.look("Done.", GOOD, ("M1", "unsure", "", ""), ("X9", "not met", "", ""), ("M1", "met", "", "")), [])
        for reply in ("", "no idea", "[]", '{"checks": "x"}', '{"checks": [1, null]}'):
            self.says(reply, reply)
            self.assertEqual(A.look(ASK, "Done.", GOOD, WANT), [], reply)

    def test_requirements_must_quote_the_request(self):
        self.says({"must": [{"need": "Has the date.", "quote": "new date 14 January"}, {"need": "Is friendly.", "quote": "be friendly"}, {"need": "x"}], "must_not": [{"need": "No supplier.", "quote": "Do not mention the supplier"}, {"need": "No date.", "quote": "14 January"}],
                   "rejects": [{"need": "y", "quote": "nowhere"}]})
        w = A.needs(ASK)
        self.assertEqual([[t for _, t in w[k]] for k in ("must", "must_not", "rejects")], [["Has the date.", "No date."][:1], ["No supplier."], []])

    def test_a_second_try_for_broken_json(self):
        self.says("no json at all", {"inputs": [{"input": "v1", "rule": "a leading v"}, {"input": "", "rule": ""}]})
        self.assertEqual(A.tries("Raise ValueError for a leading v."), ['"v1" (a leading v)'])
        broken = '{"must": [{"need": "Says "v" openly", "quote": "a leading "v""}, {"need": "ok", "quote": "fine"}], "rejects": [{"need": "No v", "quote": "a leading "v""}], "must_not": []}'
        self.assertEqual(A.D.as_json(broken), {})
        got = A.salvage(broken)
        self.assertEqual(([x["quote"] for x in got["must"]], got["rejects"]), (['a leading "v"', "fine"], [{"need": "No v", "quote": 'a leading "v"'}]))
        self.assertEqual(A.salvage("nothing here"), {})
        self.assertEqual([A.tries(t) for t in ("Rename total to total_price.", "The meeting about the error was long.", "Write a friendly refusal letter.")], [[], [], []])

    def test_edges_are_made_by_code(self):
        e = A.edges("1.2.3-a.1+b.5")
        for x in ("1.", "1.2.3-", "1.2.3-a.", "1.2.3-a.1+", "1.2.3-a.1+b.", "1..2.3-a.1+b.5", "1.2.3-a.1++b.5", ".1.2.3-a.1+b.5"):
            self.assertIn(x, e)
        self.assertEqual([A.edges(x) for x in ("", "ab", "a\nb.c", "x" * 90 + ".")], [[], [], [], []])

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            for n, b in (("a.py", b"x"), ("test_a.py", b"y"), ("b.xlsx", b"\xff\xfe\x00PK\xd8"), ("big.txt", b"z" * 300_000)):
                with open(os.path.join(d, n), "wb") as f:
                    f.write(b)
            got = A.files_of([os.path.join(d, n) for n in ("a.py", "test_a.py", "b.xlsx", "big.txt", "gone.txt")])
            self.assertEqual(sorted(got), ["a.py", "b.xlsx"])
            self.assertEqual(list(A.files_of([os.path.join(d, "test_a.py")])), ["test_a.py"])

    def test_the_handoff_forbids_doing_things_twice(self):
        t = A.handoff([("The date is missing.", "")], ['"v1" (a leading v)'])
        self.assertTrue("never repeat an order" in t and "The date is missing" in t and '"v1"' in t)


class Chat(unittest.TestCase):
    """Keep going: after the request seems done, one comparison and at most one correction."""
    def go(self, wrong, text=ASK):
        rounds, real = [], (R.ask_model, R.verdict, A.look, R.H)
        self.addCleanup(lambda: (setattr(R, "ask_model", real[0]), setattr(R, "verdict", real[1]), setattr(A, "look", real[2]), setattr(R, "H", real[3])))

        def ask_model(r, body, offset, previous=None):
            rounds.append(body["messages"])
            g = R.Round()
            g.text, g.tools = "Answer.", [{"id": "1", "name": "x__find_files", "tool": "find_files", "arguments": {}, "result": "ok", "ok": True, "at": 0, "round": len(rounds)}]
            return g
        looks = []

        def look(*a, **k):
            looks.append(a)
            if isinstance(wrong, Exception):
                raise wrong
            return wrong
        R.ask_model, R.verdict, A.look, R.H = ask_model, lambda r, x: {"met": True, "only_the_user_can": "", "missing": "", "next": ""}, look, type("H", (), {"log": staticmethod(lambda *a: None)})
        r = R.Reply("c", text, {"messages": [{"role": "user", "content": text}]}, "", True)
        t = threading.Thread(target=R.run, args=(r,), daemon=True)
        t.start()
        t.join(10)
        self.assertTrue(r.done)
        return rounds, looks, "".join(r.lines)

    def test_one_correction_at_most(self):
        rounds, looks, said = self.go([("The date is missing.", "")])
        self.assertEqual((len(rounds), len(looks)), (2, 1))
        self.assertIn("The date is missing.", rounds[1][-1]["content"])
        self.assertIn("putting this right", said)

    def test_right_work_goes_out_at_once(self):
        rounds, looks, said = self.go([])
        self.assertEqual((len(rounds), len(looks)), (1, 1))
        self.assertNotIn("Compared", said)

    def test_a_broken_check_holds_nothing_up(self):
        self.assertEqual(len(self.go(OSError("no model"))[0]), 1)

    def test_short_requests_are_left_alone(self):
        self.assertEqual(len(self.go([("x", "")], "yes, do it")[1]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
