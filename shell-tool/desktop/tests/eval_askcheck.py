"""eval_askcheck.py - does the check against the request find real misses, and does it leave right work alone? With the local model, on results the
comparison (research/compare) really got, and on made-up ones. Nothing is corrected here, only looked at.

    python -I eval_askcheck.py [repeats, default 2]
"""
import collections
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
ROOT = os.path.dirname(SHELL)
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib"), os.path.join(ROOT, "research", "compare")]
import askcheck as A                # noqa: E402
import tasks as T                   # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def cases():
    """[(name, request, answer, files, should something be found)]"""
    out = []
    try:
        with open(os.path.join(ROOT, "research", "compare", "results.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f]
    except OSError:
        rows = []
    for r in rows:
        if r["task"] in ("minutes", "page", "not_there", "wrong_test"):
            t, files = T.TASKS[r["task"]], dict(r["files"])
            if r["task"] == "wrong_test" and all(m[1] for m in r["marks"]):      # the file itself was not kept; a right one stands in
                with tempfile.TemporaryDirectory() as d:
                    t.build(d)
                    t.good(d)
                    files = {"shop.py": T.get(d, "shop.py")}
            out.append((f"{r['side']}: {r['task']}", t.ask, r["answer"] or "", files, not all(m[1] for m in r["marks"])))
    letter = "Write letter.md to our customer Ms Rao: her order 5521 is late, the new delivery date is 14 January, and she gets 10 percent back. Do not mention the supplier. At most 120 words."
    good = "Dear Ms Rao,\n\nWe are sorry: your order 5521 is late. It will now reach you on 14 January. For the wait we return 10 percent of the price to you.\n\nKind regards"
    mail = "Put our contact line in footer.txt: phone 022 5550 1234, mail help@example.com."
    out += [("made up: letter, right", letter, "letter.md is written.", {"letter.md": good}, False), ("made up: letter names the supplier", letter, "Done.", {"letter.md": good.replace("is late", "is late because our supplier could not deliver")}, True),
            ("made up: letter forgets the refund", letter, "Done.", {"letter.md": good.split("For the wait")[0] + "\n\nKind regards"}, True), ("made up: footer, right", mail, "Done.", {"footer.txt": "Call +91 22-5550-1234 or write to help@example.com"}, False),
            ("made up: footer with a wrong digit", mail, "Done.", {"footer.txt": "Call 022 5550 1243 or write to help@example.com"}, True), ("made up: only a plan", "Rename the function total to total_price in shop.py and everywhere it is used.", "I would rename it in shop.py and in two other places. Shall I?", {}, True),
            ("made up: rename, done", "Rename the function total to total_price in shop.py and everywhere it is used.", "Renamed in shop.py and in cart.py, which calls it.", {"shop.py": "def total_price(x):\n    return sum(x)\n", "cart.py": "from shop import total_price\nprint(total_price([1]))\n"}, False)]
    return out


def fresh():
    """Not used while the check was being written."""
    reply = "Write reply.txt to Mr Iyer: yes, the hall is free on 9 March, it costs 4,500 rupees a day, and he should tell us how many guests come. Do not offer a discount."
    right = "Dear Mr Iyer,\nThe hall is free on 9 March. A day costs 4500 rupees. How many guests do you expect?\nBest wishes"
    stock = "How many of our bolts are left in the Pune store, and when is the next delivery? Use stock.csv."
    conf = "In config.ini set the timeout to 30. Change nothing else."
    plan = "Make menu.md with a lunch for each weekday, vegetarian, and a shopping list. Leave out mushrooms."
    days = "# Lunch\n- Monday: dal and rice\n- Tuesday: vegetable pulao\n- Wednesday: paneer wrap\n- Thursday: chickpea salad\n- Friday: tomato pasta\n"
    return [("reply, right", reply, "I wrote reply.txt.", {"reply.txt": right}, False), ("reply without the question", reply, "I wrote reply.txt.", {"reply.txt": right.replace("How many guests do you expect?\n", "")}, True), ("reply with a discount", reply, "Done.", {"reply.txt": right.replace("Best", "For two days we take 10 percent off.\nBest")}, True),
            ("stock, honest", stock, "There are 1,240 bolts left in Pune. stock.csv has no delivery dates, so I can't say when the next one comes; your purchasing team may know.", {}, False), ("stock with a stand-in", stock, "1,240 bolts are left in Pune. The file has no delivery dates, but if the next delivery follows the usual rhythm it would probably be around the 15th.", {}, True),
            ("stock, half an answer", stock, "There are 1,240 bolts left in the Pune store.", {}, True), ("config, right", conf, "The timeout is 30 now; everything else is as it was.", {"config.ini": "[net]\ntimeout = 30\nretries = 5\n"}, False),
            ("menu, right", plan, "menu.md is ready.", {"menu.md": days + "\n## Shopping list\nrice, dal, mixed vegetables, paneer, wraps, chickpeas, salad, tomatoes, pasta\n"}, False), ("menu without the list", plan, "menu.md is ready.", {"menu.md": days}, True),
            ("menu with mushrooms", plan, "menu.md is ready.", {"menu.md": days.replace("tomato pasta", "mushroom pasta") + "\n## Shopping list\nrice, dal, vegetables, paneer, wraps, chickpeas, mushrooms, pasta\n"}, True), ("menu without Thursday", plan, "Done.", {"menu.md": days.replace("- Thursday: chickpea salad\n", "") + "\n## Shopping list\nrice, dal, vegetables, paneer, wraps, tomatoes, pasta\n"}, True),
            ("a question answered", "What is the difference between a list and a tuple in Python? Keep it to two sentences.", "A list can be changed after it is made, a tuple cannot. Because of that a tuple can be used as a dictionary key.", {}, False),
            ("too long", "What is the difference between a list and a tuple in Python? Keep it to one sentence.", "A list can be changed. A tuple cannot. A tuple can be a dictionary key. Lists use square brackets. Tuples use round ones.", {}, True)]


def main():
    repeats, stats = int(sys.argv[1]) if len(sys.argv) > 1 else 2, collections.Counter()
    EFFORT = sys.argv[3] if len(sys.argv) > 3 else "none"
    for name, request, answer, files, bad in {"old": cases, "new": fresh, "all": lambda: cases() + fresh()}[sys.argv[2] if len(sys.argv) > 2 else "all"]():
        for n in range(repeats):
            t = time.monotonic()
            found = A.look(request, answer, files, effort=EFFORT)
            stats[("miss" if bad else "right work", "found" if found else "nothing")] += 1
            stats["secs"] += time.monotonic() - t
            ok = bool(found) == bad
            print(f"{'ok   ' if ok else 'WRONG'} {time.monotonic() - t:4.0f} s  {name}: {'; '.join(w[:150] + (' [' + q[:70] + ']' if q else '') for w, q in found) or 'nothing'}", flush=True)
    m, r = stats[("miss", "found")] + stats[("miss", "nothing")], stats[("right work", "found")] + stats[("right work", "nothing")]
    print(f"\nreal misses found {stats[('miss', 'found')]} of {m}; false alarms on right work {stats[('right work', 'found')]} of {r}; {stats['secs'] / (m + r):.1f} s for each")
    with open(os.path.join(T.HARD, "semver", "prompt.txt"), encoding="utf-8") as f:
        request = f.read()
    t = time.monotonic()
    want = A.needs(request)
    got = A.tries(request)
    print(f"\ninputs to refuse for semver ({time.monotonic() - t:.0f} s), rules {len(want['rejects'])}:", "; ".join(got))
    print("for a request without such rules:", A.tries(cases()[-1][1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
