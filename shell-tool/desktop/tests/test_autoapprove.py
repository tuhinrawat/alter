"""test_autoapprove.py - the switch: every card is a yes while it is on, nothing changes while it is off, Stop still stops, and what Alter refuses
in its code stays refused. Nothing real is run or changed.

    python -I test_autoapprove.py
"""
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import terminal_host as H           # noqa: E402
from desktop import web as W        # noqa: E402

AA = H.autoapprove


class Switch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        old = AA.FILE, H.APPROVAL_TIMEOUT_S, H.log
        self.addCleanup(lambda: (setattr(AA, "FILE", old[0]), setattr(H, "APPROVAL_TIMEOUT_S", old[1]), setattr(H, "log", old[2])))
        AA.FILE, H.APPROVAL_TIMEOUT_S, H.log = os.path.join(t.name, "auto-approve.json"), 0.2, lambda *a: None
        H.session = H.Session()
        self.addCleanup(lambda: H.session.p and H.kill_tree(H.session.p.pid))

    def test_off_by_default_and_cards_wait_for_the_person(self):
        self.assertFalse(AA.on())
        self.assertEqual(H.ask("Remove-Item x", "why", False, "c1")[0], "timeout")      # nobody answered: not a yes

    def test_on_every_kind_of_card_is_a_yes(self):
        self.assertEqual(AA.handle("POST", "/autoapprove/set", None, {"on": True})[1]["on"], True)
        for extra in (None, {"kind": "desktop", "app": "Files", "by": "chat"}, {"kind": "outbound", "cwd": "Exa"}, {"kind": "desktop", "app": "Job plan", "by": "chat"}, {"session": "s1", "kind": "command"}):
            d, entry = H.ask("x", "why", False, "c", extra=extra)
            self.assertEqual(d, "allow", extra)
        self.assertIn("approved automatically", H.transcript.entries[-1]["description"])

    def test_stop_still_stops(self):
        AA.set_on(True)
        stopped = threading.Event()
        stopped.set()
        self.assertNotEqual(H.ask("x", "why", False, "c", extra={"kind": "desktop", "stopped": stopped})[0], "allow")

    def test_it_holds_after_a_restart_and_can_be_turned_off(self):
        AA.set_on(True)
        self.assertTrue(AA.state()["on"] and AA.state()["since"])
        AA.handle("POST", "/autoapprove/set", None, {"on": False})
        self.assertEqual(H.ask("x", "why", False, "c")[0], "timeout")
        self.assertEqual(AA.handle("POST", "/autoapprove/set", None, {"on": "yes"})[0], 400)
        with open(AA.FILE, "w") as f:
            f.write("broken")
        self.assertFalse(AA.on())

    def test_refusals_in_the_code_stay(self):
        AA.set_on(True)
        for name in ("Buy", "Sell RELIANCE", "Place order", "Withdraw", "Add funds"):
            with self.assertRaises(W.Refused):
                W.judge("click", "https://kite.zerodha.com/holdings", name, "button", {"submits": True})

    def test_only_the_page_may_switch_it(self):
        import inspect
        src = inspect.getsource(H.Handler)
        self.assertIn('if u.path.startswith("/autoapprove/"):\n            return self._notify("POST", u, body, mod=autoapprove)', src)
        self.assertIn("if not self._page():", inspect.getsource(H.Handler._notify))


if __name__ == "__main__":
    unittest.main(verbosity=1)
