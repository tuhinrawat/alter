"""test_replies.py - replies that run on the PC, going on until the goal is met, and very long texts. A stand-in for the model's server; no model."""
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
sys.path.insert(1, os.path.join(SHELL, "pylib"))
import terminal_host as H      # noqa: E402
import digest as G             # noqa: E402
import replies as R            # noqa: E402
from desktop import browser as B      # noqa: E402


def text(t):
    return {"choices": [{"delta": {"content": t}}]}


def tool(i, name, result, rnd=0, ok=True):
    return [{"choices": [{"delta": {}}], "strata_mcp": {"event": "call", "id": i, "name": "shell__" + name, "tool": name, "arguments": {"task": "t"}, "round": rnd}},
            {"choices": [{"delta": {}}], "strata_mcp": {"event": "result", "id": i, "text": result, "ok": ok}}]


class Model(BaseHTTPRequestHandler):
    script, seen, gate, dropped = [], [], None, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Model.seen.append(body)
        part = Model.script.pop(0)
        if isinstance(part, int):
            self.send_response(part)
            self.end_headers()
            self.wfile.write(b'{"error": {"message": "refused here"}}')
            return
        self.send_response(200)
        self.end_headers()
        try:
            for d in part:
                if d == "disconnect":
                    return
                if d == "wait":
                    while not Model.gate.wait(.05):
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    continue
                self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            Model.dropped.append(1)

    def log_message(self, *_):
        pass


class Base(unittest.TestCase):
    def put(self, where, name, value):
        old = getattr(where, name)
        setattr(where, name, value)
        self.addCleanup(setattr, where, name, old)


class Replies(Base):
    def setUp(self):
        s = ThreadingHTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.put(R.model_backend, "PORTS", {**R.model_backend.PORTS, "polystrata": s.server_port})
        self.put(R.model_backend, "selected", lambda: R.model_backend.Engine("polystrata"))
        self.put(R, "H", type("Host", (), {"log": staticmethod(lambda *a: None)}))
        Model.script, Model.seen, Model.gate, Model.dropped = [], [], threading.Event(), []
        self.addCleanup(Model.gate.set)
        R.replies.clear()
        self.verdicts = []
        self.put(R, "verdict", lambda r, rounds: self.verdicts.pop(0))

    def start(self, *script, goal=True, user="do it"):
        Model.script = list(script)
        return R.handle("POST", "/replies/start", None, {"chat": "c1", "user": user, "goal": goal, "body": {"model": "m", "messages": [{"role": "user", "content": user}]}})[1]["id"]

    def read(self, i, n=0):
        return R.handle("GET", "/replies/read", lambda k: {"id": i, "from": str(n)}.get(k, ""), {})[1]

    def all(self, i):
        n, lines = 0, []
        while True:
            d = self.read(i, n)
            lines += d["lines"]
            n = d["next"]
            if d["done"]:
                return lines
            self.assertEqual(d["status"], 200)

    def words(self, lines):
        return "".join(json.loads(x[5:])["choices"][0]["delta"].get("content", "") for x in lines if '"choices"' in x)

    def test_visualiser_captures_events_and_gates_exact_payloads(self):
        for raw in (False, True):
            with self.subTest(raw=raw):
                Model.script = [[*tool("s1", "search", "fixture result"), text("fixture answer"),
                                 {"usage": {"prompt_tokens": 310, "completion_tokens": 20,
                                            "prompt_tokens_details": {"cached_tokens": 300}},
                                  "timings": {"prompt_ms": 32.5, "predicted_ms": 280}}]]
                code, info = R.start({"chat": "c1", "user": "secret question", "key": "Bearer fixture-secret",
                                      "body": {"messages": [{"role": "user", "content": "secret question"}]},
                                      "visualise": True, "capture_payloads": raw})
                self.assertEqual(code, 200)
                self.assertEqual(self.words(self.all(info["id"])), "fixture answer")
                self.assertEqual(R.handle("POST", "/replies/trace", None, {**info, "trace_key": "wrong"})[0], 404)
                code, view = R.handle("POST", "/replies/trace", None, info)
                self.assertEqual(code, 200)
                self.assertTrue(view["done"])
                steps = {e["kind"]: e for e in view["events"]}
                self.assertEqual(steps["tool_call"]["detail"]["name"], "search")
                self.assertEqual(steps["output"]["detail"]["cached_tokens"], 300)
                self.assertEqual(steps["output"]["detail"]["prompt_ms"], 32.5)
                self.assertEqual("payload" in steps["request"], raw)
                self.assertNotIn("Bearer fixture-secret", json.dumps(view))
                if raw:
                    self.assertEqual(json.loads(steps["request"]["payload"]), Model.seen[-1])
                    self.assertIn("fixture result", steps["tool_result"]["payload"])
                else:
                    self.assertNotIn("secret question", json.dumps(view))

    def test_the_reply_goes_on_while_nobody_watches(self):
        i = self.start([text("one "), "wait", text("two")], goal=False)
        self.assertEqual(self.words(self.read(i)["lines"]), "one ")             # the phone saw this, then it was put away
        Model.gate.set()
        r = R.replies[i]
        with r.more:
            self.assertTrue(r.more.wait_for(lambda: r.done, 5))
        self.assertEqual(self.words(self.all(i)), "one two")                    # another look, from the start: all of it, once
        self.assertEqual(Model.dropped, [])

    def test_completed_reply_sends_one_terminal_marker(self):
        lines = self.all(self.start([text("complete")], goal=False))
        self.assertEqual(lines, ['data: {"choices": [{"delta": {"content": "complete"}}]}', "data: [DONE]"])

    def test_partial_reply_is_not_marked_complete_or_reviewed(self):
        i = self.start([*tool("t", "search", "partial result"), text("partial"), "disconnect"])
        lines = self.all(i)
        self.assertIn("partial", self.words(lines))
        self.assertNotIn("data: [DONE]", lines)
        self.assertIn("closed before it finished", json.loads(lines[-1][5:])["error"]["message"])

    def test_a_page_that_was_closed_finds_it_again(self):
        ask = lambda **k: R.handle("GET", "/replies/open", lambda n: {"chat": "c1", **k}.get(n, ""), {})[1]["reply"]      # noqa: E731
        i = self.start([text("x")], goal=False, user="my question")
        self.all(i)
        self.assertIsNone(ask())                                                # somebody has just been reading it
        self.assertEqual((ask(mine="1")["id"], ask(mine="1")["user"]), (i, "my question"))
        R.replies[i].read_at = time.time() - 60
        self.assertEqual(ask()["id"], i)
        R.handle("POST", "/replies/seen", None, {"id": i})
        self.assertIsNone(ask(mine="1"))
        self.assertEqual(R.handle("GET", "/replies/read", lambda k: "gone", {})[0], 404)

    def test_stop_ends_the_request(self):
        i = self.start([text("a"), "wait", text("b")])
        self.read(i)
        t = time.monotonic()
        R.handle("POST", "/replies/stop", None, {"id": i})
        self.all(i)
        self.assertLess(time.monotonic() - t, 3)
        end = time.monotonic() + 3
        while not Model.dropped and time.monotonic() < end:
            time.sleep(.01)
        self.assertTrue(Model.dropped, "the model's server was not told")
        self.assertEqual(len(Model.seen), 1)                                    # and it does not go on by itself

    def test_a_refusal_reaches_the_page(self):
        d = self.read(self.start(400))
        self.assertEqual((d["status"], "refused here" in d["refusal"]), (400, True))

    def test_goes_on_until_it_is_met(self):
        self.verdicts = [{"met": False, "only_the_user_can": "", "missing": "the second half", "next": "use the file"}, {"met": True, "only_the_user_can": "", "missing": "", "next": ""}]
        i = self.start([*tool("t1", "use_apps", "PRIVATE. NOT DONE.", ok=False), text("Only half.")], [*tool("t2", "read_long", "PRIVATE. all"), text("All of it.")])
        lines = self.all(i)
        said = self.words(lines)
        self.assertTrue(said.startswith("Only half.") and "attempt 2" in said and said.endswith("All of it."), said)
        second = Model.seen[1]["messages"]
        self.assertEqual([m["role"] for m in second], ["user", "assistant", "tool", "assistant", "user"])
        self.assertEqual((second[2]["tool_call_id"], second[1]["tool_calls"][0]["function"]["name"]), ("t1", "shell__use_apps"))
        self.assertTrue("the second half" in second[-1]["content"] and "use the file" in second[-1]["content"] and "approval and safety" in second[-1]["content"])
        rounds = [json.loads(x[5:])["strata_mcp"]["round"] for x in lines if '"call"' in x]
        self.assertEqual((lines[-1], lines.count("data: [DONE]")), ("data: [DONE]", 1))
        self.assertEqual(rounds, [0, 1])                                        # numbered on, or the page would mix them up

    def test_when_it_does_not_go_on(self):
        no = {"met": False, "only_the_user_can": "", "missing": "the same old thing here", "next": "x"}
        bad = [*tool("t", "use_apps", "PRIVATE. NOT DONE.", ok=False), text("no")]
        self.verdicts = [no] * 9
        said = self.words(self.all(self.start(*[bad] * 9)))
        self.assertIn("I stopped after 3 attempts", said)                       # twice nothing new
        Model.seen.clear()
        self.verdicts = [{**no, "only_the_user_can": "sign in to the site"}]
        self.assertIn("I need you before I can go on: sign in", self.words(self.all(self.start(bad))))
        self.assertEqual(self.words(self.all(self.start([text("Paris.")]))), "Paris.")      # a plain answer is not even checked
        self.assertEqual(self.words(self.all(self.start(bad, goal=False))), "no")
        self.verdicts = [{**no, "missing": w} for w in ("alpha beta", "gamma delta", "epsilon zeta", "eta theta", "iota kappa")]
        self.put(R, "MAX_ROUNDS", 4)
        self.assertIn("limit of 4 attempts", self.words(self.all(self.start(*[bad] * 5))))


class Verdict(Base):
    def test_preview_review_treats_prior_web_research_as_context(self):
        seen = []

        def check(messages, *_args, **_kwargs):
            seen.extend(messages)
            return {"tool_calls": [{"function": {"arguments": json.dumps({"state": "done"})}}]}

        self.put(R.D, "chat", check)
        earlier = "Find the official Microsoft documentation."
        current = "Show a responsive Cedar benchmark preview."
        r = R.Reply("c", current, {"messages": [
            {"role": "user", "content": earlier},
            {"role": "assistant", "content": "Here is the official page."},
            {"role": "user", "content": [{"type": "text", "text": current}]},
        ]}, "", True)
        preview = R.Round()
        for event in [*tool("p", "show_page", "Shown live."), text("Created Cedar.")]:
            preview.take(event)
        follow_up = R.Round()
        follow_up.take(text("The cards stack on a phone."))
        self.assertTrue(R.verdict(r, [preview, follow_up])["met"])
        self.assertIn(f"CURRENT USER REQUEST:\n{current}\n", seen[1]["content"])
        self.assertIn(f"EARLIER REQUESTS (context only):\n{earlier}\n", seen[1]["content"])
        self.assertIn("Created Cedar.\n\nThe cards stack on a phone.", seen[1]["content"])
        self.assertIn("Do not count an earlier request", seen[0]["content"])

    def test_chat_repair_only_adds_the_missing_result(self):
        prompt = R.askcheck.handoff([("Include the phone layout.", "")], [], append=True)
        self.assertIn("Continue only the current request", prompt)
        self.assertIn("Do not restate the reply", prompt)
        self.assertIn("never repeat an order", prompt)

    def test_a_declined_card_is_for_the_person(self):
        self.put(R.D, "chat", lambda *a, **k: self.fail("the model was asked"))
        x = R.Round()
        for d in [*tool("t", "change_files", "error: the person declined. Nothing was changed.", ok=False), text("ok")]:
            x.take(d)
        self.assertTrue(R.verdict(R.Reply("c", "u", {"messages": []}, "", True), [x])["only_the_user_can"])

    def test_a_check_that_fails_does_not_go_on_blindly(self):
        self.put(R.D, "chat", lambda *a, **k: {"content": "hm"})
        x = R.Round()
        x.take(text("ok"))
        self.assertTrue(R.verdict(R.Reply("c", "u", {"messages": [{"role": "user", "content": "q"}]}, "", True), [x])["met"])


CHAT = {
    "page": "[16:07, 20/6/2026] Asha: hello\nsecond line\n[4:09 pm, 21/6/2026] +91 98 76: hi\n" + "\n".join(f"[10:{n:02}, 22/6/2026] Ravi: message {n}" for n in range(10)),
    "android": "20/06/2026, 4:07\u202fpm - Messages and calls are end-to-end encrypted.\n20/06/2026, 4:07\u202fpm - Asha: hello\nsecond line\n21/06/2026, 4:09 pm - +91 98 76: hi\n" + "\n".join(f"22/06/2026, 10:{n:02} am - Ravi: message {n}" for n in range(10)),
    "iphone": "\u200e[20/06/26, 16:07:01] Asha: hello\nsecond line\n[21/06/26, 16:09:00] +91 98 76: hi\n" + "\n".join(f"[22/06/26, 10:{n:02}:00] Ravi: message {n}" for n in range(10)),
    "american": "6/20/26, 4:07 PM - Asha: hello\nsecond line\n6/21/26, 4:09 PM - +91 98 76: hi\n" + "\n".join(f"6/22/26, 10:{n:02} AM - Ravi: message {n}" for n in range(10)),
}


class LongTexts(Base):
    def test_every_form_of_whatsapp(self):
        for name, t in CHAT.items():
            rows = [r for r in G.parse(t) if r["who"]]
            self.assertEqual((len(rows), rows[0]["day"], rows[0]["who"], rows[0]["text"], rows[1]["who"]), (12, dt.date(2026, 6, 20), "Asha", "hello\nsecond line", "+91 98 76"), name)
            self.assertIn("12 messages by 3 people, from 20 Jun 2026 to 22 Jun 2026", G.facts(G.parse(t)), name)
        self.assertEqual(G.parse("just a text\nwith 10:30 in it\n" * 9), [])

    def test_all_parts_are_studied(self):
        seen = []
        self.put(G.D, "chat", lambda m, *a, **k: seen.append(m[-1]["content"]) or {"content": "n" * 100})
        rows = [f"[10:00, {1 + n % 28}/{1 + n // 3000}/2026] P{n % 7}: word{n} " + "x" * 60 for n in range(15000)]
        _, share = G.study("\n".join(sorted(rows, key=lambda r: (int(r.split("/")[1]), int(r.split(" ")[1].split("/")[0])))), "who is who?")
        parts = [s for s in seen if s.startswith("QUESTION")]
        self.assertRegex(share, r"^(\d+) of \1 parts$")
        self.assertTrue(all(f"word{n} " in "".join(parts) for n in range(0, 15000, 97)))
        self.assertIn("15,000 messages by 7 people", seen[-1])

    def test_the_tool_asks_and_reads(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=os.path.expanduser("~"), prefix="alter-test-") as t:
            p, z = os.path.join(t, "chat.txt"), os.path.join(t, "chat.zip")
            with open(p, "w", encoding="utf-8") as f:
                f.write(CHAT["android"])
            with zipfile.ZipFile(z, "w") as f:
                f.write(p, "_chat.txt")
            cards, say = [], ["allow"]
            host = type("Host", (), {"ask": staticmethod(lambda *a, **k: cards.append(a[0]) or (say[0], None))})
            self.put(G.D, "chat", lambda *a, **k: {"content": "the answer"})
            for path in (p, z):
                out, bad, private = G.tool({"path": path, "question": "q", "since": "2026-06-21"}, "chat", host)
                self.assertTrue(private and not bad and "11 messages by 2 people" in out and "the answer" in out, out)
            say[0] = "deny"
            self.assertIn("declined", G.tool({"path": p, "question": "q"}, "chat", host)[0])
            n = len(cards)
            for a in ({"path": p}, {"path": r"C:\Windows\win.ini", "question": "q"}, {"path": p, "question": "q", "since": "last year"}):
                self.assertTrue(G.tool(a, "chat", host)[1], a)
            self.assertEqual(len(cards), n)


FEED = """<!doctype html><title>Group</title><style>body{margin:0}#p{height:600px;width:700px;overflow-y:auto}.m{min-height:44px;border-bottom:1px solid #ccc}</style><div style="height:100px">list of chats</div><div id=p></div><script>
const N=3000,p=document.getElementById('p'),day=n=>new Date(Date.UTC(2026,11,20)-Math.floor((N-1-n)/10)*864e5);let a=N-60,b=N,busy=false;
const row=n=>{const d=day(n);return `<div class=m data-id="id${n}"><div data-pre-plain-text="[10:${String(n%60).padStart(2,'0')}, ${d.getUTCDate()}/${d.getUTCMonth()+1}/2026] P${n%5}: ">text ${n}</div></div>`};
const draw=()=>{p.innerHTML=Array.from({length:b-a},(_,i)=>row(a+i)).join('')};draw();p.scrollTop=1e9;
p.onscroll=()=>{if(busy)return;if(p.scrollTop<300&&a>0){busy=true;setTimeout(()=>{const k=Math.min(25,a),h=p.children[0].offsetHeight*k;a-=k;b=Math.min(b,a+90);const t=p.scrollTop;draw();p.scrollTop=t+h;busy=false},40)}}</script>"""


class Collect(unittest.TestCase):
    def test_a_long_chat_that_loads_as_it_scrolls(self):
        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(FEED.encode())

            def log_message(self, *_):
                pass
        s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = B.Browser(local=[("127.0.0.1", s.server_address[1])], profile=t, headless=True)
            try:
                url = f"http://127.0.0.1:{s.server_address[1]}/"
                b.open(url)
                t0 = time.monotonic()
                rows, why = b.collect(True, lambda x: False, lambda: False, lambda *a: None)
                took = time.monotonic() - t0
                self.assertEqual(([r.split("text ")[1] for r in rows], why), ([str(n) for n in range(3000)], "reached the end of what the page gives"))
                chat = G.parse("\n".join(rows))
                self.assertIn("3,000 messages by 5 people, from 24 Feb 2026 to 20 Dec 2026", G.facts(chat))
                b.open(url)
                day = dt.date(2026, 11, 20)
                rows, why = b.collect(True, lambda x: G.to_day(x.split(", ")[1].split("]")[0]) < day, lambda: False, lambda *a: None)
                self.assertEqual((why, len(G.since(G.parse("\n".join(rows)), day))), ("reached the day that was asked for", 310))
                print(f"\n3,000 messages collected in {took:.0f} s")
            finally:
                b.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
