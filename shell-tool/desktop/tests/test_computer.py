"""test_computer.py - the Computer panel's backend: nothing happens without a yes, and Stop works while a card is waiting.

    python -I test_computer.py
The real terminal_host.ask() is used; the helper and the model are stand-ins, so no window and no model are needed.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402
import tempfile                 # noqa: E402
H.autoapprove.FILE = os.path.join(tempfile.mkdtemp(), "auto-approve.json")      # the person's own switch (maybe on) must not answer these cards
import computer as C           # noqa: E402
import agent as G              # noqa: E402

def control(ref, role, name, value, *actions, **kw):
    return {"ref": ref, "role": role, "name": name, "value": value, "length": len(value or ""), "range": None, "state": None, "scrolled": None,
            "enabled": True, "actions": list(actions), **kw}


SAVE = control("s1e1", "Button", "Save", None, "press")
NAME = control("s1e2", "Edit", "Name", "old", "set_text")
VOL = control("s1e3", "Slider", "Volume", "30", "set_number", range="0 to 100")


class FakeHelper:
    """Window 1 is Demo, 3 is Mail; Notes and Calc can be started (as 4 and 5); Notes keeps documents in tabs."""
    def __init__(self):
        self.acts, self.answers = [], {}                  # answers: control name -> a result, or an error to raise
        self.reads, self.started, self.same = set(), [], True

    def ask(self, op, **kw):
        if op == "windows":
            return {"windows": [{"hwnd": 1, "app": "Demo", "title": "Demo", "blocked": False, "minimized": False},
                                {"hwnd": 3, "app": "Mail", "title": "Inbox", "blocked": False, "minimized": False},
                                {"hwnd": 2, "app": "chrome", "title": "", "blocked": True, "minimized": False}]}
        if op == "apps":
            return {"apps": ["Calc", "Notes"]}
        if op == "launch":
            self.started.append(kw["name"])
            return {"hwnd": 4 if kw["name"] == "Notes" else 5, "app": kw["name"], "title": "my diary" if kw["name"] == "Notes" else "Calc", "isNew": False, "documents": kw["name"] == "Notes"}
        if op in ("show", "tuck"):
            self.asked = [*getattr(self, "asked", []), op]
            return {"shown": True}
        if op == "shape":
            return {"same": self.same}
        if op == "read":
            self.reads.add(kw["hwnd"])
            if kw["hwnd"] != 1:
                return {"app": "Other", "title": "Other", "controls": [control(f"s{kw['hwnd']}e1", "Button", "Send", None, "press")], "more": 0}
            return {"app": "Demo", "title": "Demo", "controls": [SAVE, NAME, VOL], "more": 0}
        self.acts.append(kw)
        r = self.answers.get(kw["name"], {"done": "done", "finished": True, "now": None, "as_asked": None})
        if isinstance(r, Exception):
            raise r
        return r


def change(*steps):
    return call("change", steps=[dict(zip(("ref", "action", "text"), x)) if x[1] != "set_number" else {"ref": x[0], "action": x[1], "number": x[2]} for x in steps], why="w")


def call(name, **a):
    return {"content": "", "tool_calls": [{"id": "t", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}]}


FINISH = call("finish", done=True, summary="saved")
SPLIT = {"content": '{"parts": [{"part": "it is saved", "values": []}]}'}


def checked(state="met", proof=("S1",), **kw):
    return {"content": json.dumps({"parts": [{"n": 1, "state": state, "proof": list(proof), "why": "w"}], "unasked": [], **kw})}


CHECK = checked()


class ComputerTest(unittest.TestCase):
    def setUp(self):
        H.log = lambda *_: None
        H.session = type("S", (), {"cwd": "C:\\"})()
        H.denied.clear()
        C.init(H)
        H.pending.clear()
        C.D.settle = lambda helper, hwnd, *a, **k: helper.ask("read", hwnd=hwnd)      # no window here that needs time to settle
        C.task, C.helper = None, FakeHelper()
        self.model(change(("s1e1", "press")), FINISH, CHECK)

    def model(self, *replies):
        left, self.seen = iter(replies), []
        def chat(msgs, *a, **k):
            if msgs[0]["content"].startswith("Split"):                # asked for while the card is open, so at any moment
                return SPLIT
            self.seen.append(msgs[-1]["content"])
            return next(left)
        C.D.chat = chat

    def until(self, cond):
        end = time.monotonic() + 10
        while not cond():
            self.assertLess(time.monotonic(), end, "timed out")
            time.sleep(0.005)

    def card(self):
        self.until(lambda: [v for v in list(H.pending.values()) if v["decision"] is None])
        return next(v for v in H.pending.values() if v["decision"] is None)

    def begin(self, text='Press "Save" (Button)'):
        self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
        item = self.card()
        self.assertEqual((item["kind"], item["command"], item["goal"]), ("desktop", text, "save"))
        self.assertEqual(C.helper.acts, [], "acted before the answer")
        return item

    def answer(self, item, decision):
        item["decision"] = decision
        item["event"].set()
        self.until(lambda: not C.task["running"])

    def test_allow(self):
        self.answer(self.begin(), "allow")
        self.assertEqual(len(C.helper.acts), 1)
        self.assertTrue(C.task["done"] and C.task["verified"])
        json.dumps(C.status())

    def test_deny_ends_the_task_and_is_not_remembered(self):
        self.answer(self.begin(), "deny")
        self.assertEqual((C.helper.acts, C.task["done"]), ([], False))
        self.assertIn("declined", C.task["summary"])
        self.model(change(("s1e1", "press")))
        self.answer(self.begin(), "deny")

    FORM = change(("s1e2", "set_text", "new\n2. Press x"), ("s1e3", "set_number", 40), ("s1e1", "press"))
    FORM_CARD = ('1. Type into "Name", replacing the 3 characters in it\n   | new\n   | 2. Press x\n'
                 '2. Set "Volume" to 40 (now 30)\n3. Press "Save" (Button)')

    def test_one_card_for_several_changes(self):
        self.model(self.FORM, FINISH, CHECK)
        item = self.begin(self.FORM_CARD)
        self.assertEqual([x["text"] for x in item["steps"]], ["new\n2. Press x", None, None])
        self.answer(item, "allow")
        self.assertEqual([x["name"] for x in C.helper.acts], ["Name", "Volume", "Save"])

    def test_declined_set_runs_nothing(self):
        self.model(self.FORM)
        self.answer(self.begin(self.FORM_CARD), "deny")
        self.assertEqual((C.helper.acts, [x["result"] for x in C.task["steps"]]), ([], ["declined"] * 3))

    def test_set_stops_at_the_first_failure(self):
        for bad in ({"done": "number set", "finished": True, "now": "35", "as_asked": False}, C.D.DesktopError("changed", "it changed"),
                    C.D.DesktopError("unclear", "maybe")):
            C.helper = FakeHelper()
            C.helper.answers["Volume"] = bad
            self.model(self.FORM, call("finish", done=False, summary="no"))
            self.answer(self.begin(self.FORM_CARD), "allow")
            self.assertEqual([x["name"] for x in C.helper.acts], ["Name", "Volume"])
            self.assertEqual(C.task["steps"][2]["result"], "not run")

    def test_buttons_in_a_row_stop_when_the_window_changes(self):
        for same, want in ((True, ["Save", "Save", "Volume"]), (False, ["Save"])):
            C.helper = FakeHelper()
            C.helper.same = same
            self.model(change(("s1e1", "press"), ("s1e1", "press"), ("s1e3", "set_number", 40)), call("finish", done=False, summary="no"))
            self.answer(self.begin('1. Press "Save" (Button)\n2. Press "Save" (Button)\n3. Set "Volume" to 40 (now 30)'), "allow")
            self.assertEqual([x["name"] for x in C.helper.acts], want)
            self.assertEqual([x["result"] for x in C.task["steps"]].count("not run"), 3 - len(want))

    def free(self, *replies):
        """A task without a picked window. -> its first card"""
        self.model(*replies)
        self.assertEqual(C.start({"hwnd": 0, "goal": "save"})[0], 200)
        item = self.card()
        self.assertEqual((C.helper.reads, C.helper.started, C.helper.acts), (set(), [], []), "read or started before the answer")
        return item

    def allow(self, item, reads=None):
        item["decision"] = "allow"
        item["event"].set()

    def test_windows_and_apps_need_a_yes_once(self):
        item = self.free(call("use_windows", windows=["w2"], open_apps=["calc"], why="w"), change(("s3e1", "press")), call("use_windows", windows=["w2"], why="back"),
                         change(("s5e1", "press")), FINISH, CHECK)
        self.assertEqual(item["command"], '1. Read and use the open window "Inbox" (Mail)\n2. Open the app "Calc"')
        self.allow(item)
        self.until(lambda: not H.pending or item not in H.pending.values())
        item = self.card()
        self.assertEqual((item["command"], C.helper.reads, C.helper.started), ('Press "Send" (Button)', {3, 5}, ["Calc"]))
        self.allow(item)
        self.until(lambda: item not in list(H.pending.values()))
        self.answer(self.card(), "allow")                             # the next card is for the other window: going back asked nothing
        self.assertEqual([x["ref"] for x in C.helper.acts], ["s3e1", "s5e1"])
        self.assertTrue(C.task["done"])

    def test_declined_window_is_never_read(self):
        self.answer(self.free(call("use_windows", windows=["w1"], open_apps=["Notes"], why="w")), "deny")
        self.assertEqual((C.helper.reads, C.helper.started, C.task["done"]), (set(), [], False))

    def test_a_document_that_came_up_with_the_app_is_asked_for(self):
        item = self.free(call("use_windows", open_apps=["Notes"], why="w"))
        self.allow(item)
        self.until(lambda: item not in list(H.pending.values()))
        item = self.card()
        self.assertEqual((item["command"], C.helper.reads), ('Read and use the open window "my diary" (Notes)', set()))
        self.answer(item, "deny")
        self.assertEqual(C.helper.reads, set())

    def test_unknown_windows_and_apps_never_reach_the_card(self):
        for bad in ({"windows": ["w9"]}, {"open_apps": ["cmd"]}, {"open_apps": ["C:\\x.exe"]}, {"windows": [3]}, {}):
            self.model(call("use_windows", why="w", **bad), change(("s1e1", "press")), call("finish", done=False, summary="no"))
            self.assertEqual(C.start({"hwnd": 0, "goal": "save"})[0], 200)
            self.until(lambda: not C.task["running"])
            self.assertEqual((C.helper.reads, C.helper.started, C.helper.acts, C.task["summary"]), (set(), [], [], "no"), bad)
            self.assertIn("call use_windows first", self.seen[2])

    def test_unclear_step_is_never_repeated_silently(self):
        for code, why in (("unclear", "not known whether"), ("helper", "not known whether"), (None, "nothing in the window changed")):
            C.helper = FakeHelper()
            if code:
                C.helper.answers["Save"] = C.D.DesktopError(code, "x")
            self.model(change(("s1e1", "press")), change(("s1e1", "press")))
            item = self.begin()
            item["decision"] = "allow"
            item["event"].set()
            self.until(lambda: len(self.seen) == 2)
            again = self.card()
            self.assertEqual(len(C.helper.acts), 1, "repeated without asking")
            self.assertIn(why, again["steps"][0]["warn"])
            self.answer(again, "deny")

    def test_bad_steps_never_reach_the_card(self):
        for bad in ([], "x", [{"ref": "s9e9", "action": "press"}], [{"ref": "s1e3", "action": "set_number", "number": "NaN"}],
                    [{"ref": "s1e1", "action": "scroll"}], [{"ref": "s1e3", "action": "set_number", "number": 5}] * 2, [{"ref": "s1e2", "action": "set_text"}]):
            self.model(call("change", steps=bad, why="w"), call("finish", done=False, summary="no"))
            self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
            self.until(lambda: not C.task["running"])
            self.assertEqual((C.helper.acts, H.pending, C.task["summary"]), ([], {}, "no"), bad)
            self.assertIn("nothing was changed", self.seen[1])

    def test_the_name_decides_when_ref_and_name_disagree(self):
        step = lambda ref, name: call("change", steps=[{"name": name, "ref": ref, "action": "press"}], why="w")      # noqa: E731
        self.model(step("s1e2", " save"), call("finish", done=False, summary="no"))
        self.answer(self.begin(), "allow")                            # the ref is the Name field's, the card and the press are Save's
        self.assertEqual([x["ref"] for x in C.helper.acts], ["s1e1"])
        C.helper = FakeHelper()
        self.model(step("s1e1", "Delete"), call("finish", done=False, summary="no"))
        self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
        self.until(lambda: not C.task["running"])
        self.assertEqual((C.helper.acts, H.pending), ([], {}))
        self.assertIn('s1e1 is "Save", not "Delete"', self.seen[1])

    def test_a_gap_gives_the_worker_one_more_try(self):
        for second, good in ((CHECK, True), (checked("not met"), False)):
            C.helper = FakeHelper()
            self.model(change(("s1e1", "press")), FINISH, checked("not shown"), FINISH, second)
            self.answer(self.begin(), "allow")
            self.assertEqual((C.task["done"], C.task["verified"], len(C.helper.acts)), (True, good, 1))
            self.assertIn("could not confirm everything", self.seen[3])
            json.dumps(C.status())

    def verdict(self, reply, *more, needs=(("the name is Asha Verma", ["Asha Verma"]),), name="Asha Verma", result="text set"):
        before = {"app": "Demo", "title": "Demo", "controls": [NAME, VOL], "more": 0}
        after = {"app": "Demo", "title": "Demo", "controls": [{**NAME, "ref": "s9e2", "value": name}, {**VOL, "ref": "s9e3"}], "more": 0}
        step = {"app": "Demo", "action": "set_text", "control": "Name", "text": name, "result": result}
        self.model(reply, *more)
        return C.D.check("g", [(before, after)], [step], "", list(needs))

    def test_met_needs_evidence_that_exists(self):
        self.assertTrue(self.verdict(checked(proof=["s9e2"]))["ok"])
        self.assertTrue(self.verdict(checked(proof=["C1.1", "[S1]"]))["ok"])
        for bad in ([], ["s1e2"], ["S2"], ["the window"]):            # nothing, how it was before, a step that was not, no id
            r = self.verdict(checked(proof=bad), checked(proof=bad))
            self.assertEqual((r["ok"], r["parts"][0]["state"]), (False, "not shown"), bad)
        self.assertTrue(self.verdict(checked(proof=["S2"]), checked(proof=["S1"]))["ok"])          # put right when told
        self.assertFalse(self.verdict({"content": "all good"}, {"content": "all good"})["ok"])
        for result in ("refused: x", "not run", "declined", "not known whether it happened (x)", "text set, but read back as \"x\": not as asked"):
            self.assertFalse(self.verdict(checked(proof=["S1"]), checked(proof=["S1"]), result=result)["ok"], result)

    def test_a_fresh_look_at_the_picture_is_evidence(self):
        self.model(checked(proof=["P1"]), checked(proof=["P2"]), checked(proof=["P2"]))
        self.assertTrue(C.D.check("g", [], [], "", [("the 1 year view is shown", ["1 year"])], ["Showing: 1 year"])["ok"])
        self.assertFalse(C.D.check("g", [], [], "", [("the 1 year view is shown", [])], ["Showing: 1 year"])["ok"])

    def test_exact_values_are_compared_here(self):
        r = self.verdict(checked(proof=["s9e2"]), name="Asha Varma")  # the model says met all the same
        self.assertEqual((r["ok"], r["parts"][0]["state"]), (False, "not met"))
        self.assertFalse(self.verdict(checked(proof=["s9e3"]), needs=(("the volume is 3", ["3"]),))["ok"])        # it is 30
        self.assertTrue(self.verdict(checked(proof=["s9e2"]), name='say "hi"\nthere', needs=(("n", ['Say "hi" there']),))["ok"])

    def test_a_change_nobody_asked_for_is_reported(self):
        r = self.verdict(checked(proof=["s9e2"], unasked=[{"id": "C1.1", "why": "not in the goal"}]))
        self.assertEqual((r["ok"], r["parts"][-1]["state"], r["parts"][-1]["need"]), (False, "not met", "Nothing is changed that was not asked for"))

    def test_already_so_needs_no_card(self):
        self.model(change(("s1e2", "set_text", "old"), ("s1e3", "set_number", 30)), FINISH, checked(proof=["A1"]))
        self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
        self.until(lambda: not C.task["running"])
        self.assertEqual((C.helper.acts, C.task["done"]), ([], True))

    def test_stop_while_a_card_waits(self):
        self.begin()
        C.stop()
        self.until(lambda: not C.task["running"])
        self.assertEqual((C.helper.acts, H.pending), ([], {}))
        self.assertIn("stopped", C.task["summary"])

    def ask_tool(self, by="chat", call_id="chat 7", name="use_apps", **args):
        """A tool call as the chat makes it, in its own thread. -> a list that gets the answer"""
        got = []
        threading.Thread(target=lambda: got.append(C.tool(name, args or {"task": "save it"}, by, call_id, "save it in Demo")), daemon=True).start()
        return got

    def test_asked_from_the_chat(self):
        self.model(call("use_windows", windows=["w1"], why="w"), change(("s1e1", "press")), FINISH, CHECK)
        got = self.ask_tool()
        item = self.card()
        self.assertEqual((item["by"], item["goal"], item["command"], C.helper.reads), ("chat", "save it", 'Read and use the open window "Demo" (Demo)', set()))
        item["decision"] = "allow"
        item["event"].set()
        self.until(lambda: item not in list(H.pending.values()))
        self.answer(self.card(), "allow")
        self.until(lambda: got)
        text, failed, private = got[0]
        self.assertTrue(text.startswith("PRIVATE. DONE, and checked"), text)
        self.assertIn("RESULT: saved", text)
        self.assertEqual((failed, private), (False, True))
        self.assertNotIn("asked", C.status()["task"])
        json.dumps(C.status())

    def test_stopping_the_reply_stops_the_task(self):
        self.model(call("use_windows", windows=["w1"], why="w"))
        got = self.ask_tool()
        self.card()
        C.cancel("chat 8")                                            # another reply
        self.assertTrue(C.task["running"])
        C.cancel("chat 7")
        self.until(lambda: got)
        self.assertEqual((C.helper.reads, H.pending, C.task["running"]), (set(), {}, False))
        self.assertIn("NOT DONE", got[0][0])

    def test_a_long_task_is_waited_for_again(self):
        self.model(call("use_windows", windows=["w1"], why="w"))
        wait, C.TOOL_WAIT_S = C.TOOL_WAIT_S, 0.05
        self.addCleanup(lambda: setattr(C, "TOOL_WAIT_S", wait))
        got = self.ask_tool()
        self.until(lambda: got)
        self.assertIn("Call computer_result", got[0][0])
        self.assertTrue(C.tool("computer_result", {}, "code", "code 1", "")[1], "Code mode got the chat's task")
        again = self.ask_tool(call_id="chat 9", name="computer_result", task=None)
        self.until(lambda: again)
        C.cancel("chat 9")                                            # the later call now stands for the task
        self.until(lambda: not C.task["running"])

    def test_stopped_in_the_moment_before_the_card(self):
        real = H.ask
        self.addCleanup(lambda: setattr(H, "ask", real))
        H.ask = lambda *a, **k: (C.stop(), real(*a, **k))[1]             # the stop finds no card yet
        self.assertEqual(C.start({"hwnd": 1, "goal": "save"})[0], 200)
        self.until(lambda: not C.task["running"])
        self.assertEqual((C.helper.acts, H.pending), ([], {}))

    def test_tasks_wait_for_their_turn(self):
        item = self.begin()                                            # an app task that has a card open
        first = C.task
        text, bad, private = C.tool("use_apps", {"task": "second one", "wait": False}, "chat", "chat 1", "")
        second = C.task
        self.assertTrue(text.startswith("STARTED task " + second["id"]) and "waits until" in text and not bad and not private, text)
        self.assertTrue(first["running"] and second["waiting"] and not second["steps"])
        C.cancel("chat 1")                                             # that reply ended; the task was to go on by itself
        self.assertTrue(second["running"])
        C.stop(second["id"])
        self.until(lambda: not second["running"])
        self.assertTrue(first["running"])                              # only the one that was meant
        self.assertIn("before it began", second["summary"])
        self.assertEqual([t["id"] for t in C.status()["tasks"]][:2], [first["id"], second["id"]])
        self.answer(item, "deny")
        self.until(lambda: not first["running"])
        self.assertIn("before it began", C.tool("computer_result", {"task": second["id"]}, "chat", "chat 2", "")[0])
        self.assertTrue(C.tool("computer_result", {"task": "nope"}, "chat", "chat 2", "")[1])
        self.until(lambda: not C.busy() and not C.lanes["apps"].locked())

    def test_a_browser_task_runs_beside_an_app_task(self):
        went, go = [], threading.Event()

        class Quiet:
            def __init__(self, **k):
                pass

            def close(self):
                pass
        real = C.B.Browser, C.W.run_task, C.note_logins, C.signing
        self.addCleanup(lambda: (setattr(C.B, "Browser", real[0]), setattr(C.W, "run_task", real[1]), setattr(C, "note_logins", real[2]), setattr(C, "signing", real[3])))
        C.B.Browser, C.note_logins, C.signing = Quiet, lambda b: None, []

        def work(b, goal, *a, **k):
            went.append(goal)
            go.wait(5)
            return {"done": True, "verified": True, "summary": "result of " + goal, "why": "", "parts": [], "private": False}
        C.W.run_task = work
        item = self.begin()                                            # the app task sits at its card all the while
        ids = [C.tool("use_browser", {"task": g, "wait": False}, "chat", "c", "")[0].split()[2].strip(".,") for g in ("one", "two")]
        self.until(lambda: went == ["one"])
        self.assertEqual([t["waiting"] for t in C.status()["tasks"]][:3], [False, False, True])
        go.set()
        self.assertIn("result of two", C.tool("computer_result", {"task": ids[1]}, "chat", "c", "")[0])
        self.assertIn("result of one", C.tool("computer_result", {"task": ids[0]}, "chat", "c", "")[0])
        self.assertEqual(went, ["one", "two"])
        self.answer(item, "deny")
        self.until(lambda: not C.busy())

    def test_no_empty_task(self):
        self.assertTrue(C.tool("use_browser", {}, "chat", "chat 1", "")[1])

    def test_code_mode_keeps_private_things_on_this_pc(self):
        G.init(H)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s = G.Session(tmp.name)
        s.messages = [{"role": "user", "content": "how is my portfolio?"}]
        G.sessions[s.id] = s
        real, sent = (H.computer, G.F.call), []
        self.addCleanup(lambda: (setattr(H, "computer", real[0]), setattr(G.F, "call", real[1]), G.sessions.pop(s.id)))
        G.F.call = lambda *a, **k: sent.append(1)
        heard = []
        H.computer = type("X", (), {"tool": staticmethod(lambda name, args, by, call_id, asked, tainted=None: heard.append((by, asked)) or ("INFY 10", False, True)), "cancel": staticmethod(lambda c: None)})
        G.fcall("plan", "x", session=s.id)
        self.assertEqual(sent, [1])
        self.assertEqual(G.do_tool(s, "use_browser", {"task": "t"}, "1"), ("INFY 10", True))
        self.assertEqual((s.private, heard), (True, [("code", "how is my portfolio?")]))
        with self.assertRaises(G.F.Refused):
            G.fcall("rescue", "x", session=s.id)
        self.assertEqual((sent, G.check_ready(s), G.review(s, "diff", "")[0]), ([1], None, 400))
        s.kind = "worker"
        self.assertNotIn("use_browser", [t["function"]["name"] for t in G.tools_for(s)])
        self.assertFalse(G.do_tool(s, "use_browser", {"task": "t"}, "1")[1])
        s.kind, s.mode = None, "plan"
        self.assertNotIn("use_browser", [t["function"]["name"] for t in G.tools_for(s)])

    def test_a_chat_that_used_the_computer_is_not_fact_checked(self):
        F, sent = G.F, []
        real = F.factcheck, F.fact_get, F.settings
        self.addCleanup(lambda: (setattr(F, "factcheck", real[0]), setattr(F, "fact_get", real[1]), setattr(F, "settings", real[2])))
        F.factcheck, F.fact_get, F.settings = lambda *a: sent.append(a), lambda fid: None, lambda: {"level": "full", "chat_checks": True}
        ask = lambda **kw: F.handle("POST", "/frontier/factcheck", lambda k: "", {"id": "fc-12345", "question": "q", "answer": "INFY 10", "sources": [], **kw}, None)[1]["status"]      # noqa: E731
        for kw in ({}, {"computer": True}, {"computer": None}, {"computer": "false"}, {"computer": True, "on_demand": True}):
            self.assertEqual(ask(**kw), "not_run", kw)
        self.assertEqual(sent, [])
        self.assertEqual(ask(computer=False), "checking")
        self.until(lambda: len(sent) == 1)

    def test_one_at_a_time_and_blocked_windows(self):
        item = self.begin()
        most, C.MAX_ACTIVE = C.MAX_ACTIVE, 1
        self.addCleanup(lambda: setattr(C, "MAX_ACTIVE", most))
        self.assertEqual(C.start({"hwnd": 1, "goal": "x"})[0], 409)
        self.answer(item, "deny")
        self.assertEqual(C.start({"hwnd": 2, "goal": "x"})[0], 400)
        self.assertEqual(C.start({"hwnd": 1, "goal": " "})[0], 400)


class OnlineCommands(unittest.TestCase):
    def test_the_card_warns_in_a_private_chat(self):
        seen, real = [], (H.ask, H.outbound.holds_private)
        self.addCleanup(lambda: (setattr(H, "ask", real[0]), setattr(H.outbound, "holds_private", real[1])))
        H.ask = lambda command, about, *a, **k: (seen.append(about), ("deny", None))[1]
        for private, command, warned in ((True, "Invoke-RestMethod -Uri $u", True), (True, "curl.exe example.com", True), (True, r"copy a.txt \\server\share", True), (True, "git push", True),
                                         (True, r"Get-ChildItem C:\Users -Filter *.pdf", False), (True, r"cat C:\curly\a.txt", False), (False, "irm https://example.com", False)):
            H.outbound.holds_private = lambda p=private: p
            H.run_tool({"command": command, "description": "what it does"}, None)
            self.assertEqual(seen[-1].startswith("GOES ONLINE"), warned, command)
            self.assertTrue(seen[-1].endswith("what it does"))


class SignInWindow(unittest.TestCase):
    class P:
        def __init__(self, over=False):
            self.over = over

        def poll(self):
            return 0 if self.over else None

    def setUp(self):
        self.opened, self.marked, self.closed = [], [], []
        first, real = self.P(), (C.B.sign_in, C.B.ask_to_close, C.A.load, C.A.find, C.A.local_pairs, C.A.signed_in, C.A.overview, C.signing)
        self.first, self.looks, look = first, [], C.look_at_logins
        C.look_at_logins = lambda: self.looks.append(1)
        self.addCleanup(lambda: setattr(C, "look_at_logins", look))

        def restore():
            first.over = True
            C.B.sign_in, C.B.ask_to_close, C.A.load, C.A.find, C.A.local_pairs, C.A.signed_in, C.A.overview, C.signing = real
        self.addCleanup(restore)

        def sign_in(url, local):
            self.opened.append(url)
            return first if len(self.opened) == 1 else self.P(over=True)      # a second start hands the site to the open window and ends
        C.B.sign_in, C.B.ask_to_close = sign_in, lambda p: (self.closed.append(p), setattr(p, "over", True))
        C.A.load, C.A.find, C.A.local_pairs = dict, lambda d, i: {"id": i, "url": f"https://{i}.test/"}, lambda: ()
        C.A.signed_in, C.A.overview, C.signing = self.marked.append, lambda: {"accounts": []}, []

    def post(self, p, **body):
        return C.accounts("POST", p, body)[1]

    def test_another_site_opens_while_the_window_is_open(self):
        self.assertEqual(self.post("/signin", id="gmail")["signing_all"], ["gmail"])
        d = self.post("/signin", id="kite")
        self.assertEqual((d["signing"], d["signing_all"], self.opened), ("gmail", ["gmail", "kite"], ["https://gmail.test/", "https://kite.test/"]))
        self.assertEqual(C.start({"goal": "x", "hwnd": "browser"})[0], 409)                   # Alter's own use still waits for it
        with self.assertRaises(C.A.AccountError):
            C.browser_free()
        self.post("/signin-done")
        self.assertEqual(self.closed, [self.first])
        self.assertEqual(C.accounts("GET", "", {})[1]["signing_all"], [])
        end = time.monotonic() + 5
        while len(self.marked) < 2 and time.monotonic() < end:
            time.sleep(.02)
        self.assertEqual(self.marked, ["gmail", "kite"])                                       # both were signed in to in that window
        while not self.looks and time.monotonic() < end:
            time.sleep(.02)
        self.assertEqual(len(self.looks), 1)                                                   # then it is looked at which of them really are


class Dismiss(unittest.TestCase):
    def test_a_closed_finished_bar_stays_closed(self):
        """The person closed "Finished": the task leaves status() for good (a refresh or another device asked again and got it back)."""
        t = {"id": "abc12345", "background": True, "ended_at": time.time(), "goal": "g", "app": "Alter's browser", "steps": [], "running": False, "done": True, "verified": True, "summary": "", "why": "", "parts": [], "secs": 1}
        C.finished.insert(0, t)
        self.addCleanup(lambda: C.finished.remove(t))
        self.assertIn("abc12345", [x["id"] for x in C.status()["tasks"]])
        self.assertEqual(C.handle("POST", "/computer/dismiss", lambda k: "", {"id": "abc12345"})[0], 200)
        self.assertNotIn("abc12345", [x["id"] for x in C.status()["tasks"]])
        self.assertEqual(C.handle("POST", "/computer/dismiss", lambda k: "", {"id": "nope"})[0], 404)


if __name__ == "__main__":
    threading.excepthook = lambda a: sys.stderr.write(f"thread error: {a.exc_value!r}\n")
    unittest.main(verbosity=2)
