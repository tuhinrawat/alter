"""savings.py - what would the same work have cost on a frontier API alone, vs what hybrid Strata actually spent?

For each run in results-hard.jsonl, the local requests Strata served during that run's time window (local-requests.jsonl,
recorded by token_sampler.py) are priced at API rates. Re-used prompt tokens are priced as prompt-cache reads, the rest as
fresh input (plus the 1.25x cache-write premium, since an API agent would cache them), output at the output rate.
Electricity for the local run is added to the hybrid side.
"""
import json, os, sys, collections
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES = {  # $ per million tokens: input, cache read, output  (Anthropic list prices, Dec 2026)
    "Opus 5.5": (4.00, 0.20, 20.00),
    "Sonnet 5.5": (2.00, 0.10, 10.00),
    "Haiku 5.5": (0.10, 0.01, 0.50),
}
WATTS = 350          # whole-PC draw while the model generates (GPU ~220 W + CPU/RAM/board); conservative
KWH_USD = 0.10       # ~Rs 8.5 per kWh
SET = sys.argv[1] if len(sys.argv) > 1 else "hard"
runs = [json.loads(l) for l in open(os.path.join(HERE, f"results-{SET}.jsonl"), encoding="utf-8")]
reqs = [json.loads(l) for l in open(os.path.join(HERE, "local-requests.jsonl"), encoding="utf-8")]
latest = {}
for r in runs:
    latest[(r["cond"], r["task"])] = r


def price(tok, model):
    pin, pcache, pout = PRICES[model]
    fresh = tok["prompt"] - tok["reused"]
    return (fresh * pin * 1.25 + tok["reused"] * pcache + tok["out"] * pout) / 1e6


rows = []
for (cond, task), r in sorted(latest.items()):
    t1 = r["time"]; t0 = t1 - r["secs"] - 2
    mine = [q for q in reqs if t0 <= q["time"] <= t1 + 1]
    tok = {"n": len(mine), "prompt": sum(q["prompt_tokens"] or 0 for q in mine), "reused": sum(q["reused"] or 0 for q in mine),
           "out": sum(q["output_tokens"] or 0 for q in mine)}
    energy = r["secs"] * WATTS / 3.6e6 * KWH_USD
    rows.append({"cond": cond, "task": task, "pass": r["all_pass"], "secs": r["secs"], "tok": tok, "frontier": r["frontier_cost"],
                 "energy": energy, **{m: price(tok, m) for m in PRICES}})

print(f"{'cond':7}{'task':10}{'ok':>3}{'reqs':>5}{'prompt':>8}{'cached':>8}{'out':>7}{'hybrid $':>9}{'Opus $':>8}{'Sonnet $':>9}")
agg = collections.defaultdict(lambda: collections.Counter())
for x in rows:
    t = x["tok"]
    print(f"{x['cond']:7}{x['task']:10}{'Y' if x['pass'] else 'n':>3}{t['n']:5}{t['prompt']:8}{t['reused']:8}{t['out']:7}"
          f"{x['frontier'] + x['energy']:9.4f}{x['Opus 5.5']:8.4f}{x['Sonnet 5.5']:9.4f}")
    a = agg[x["cond"]]
    a["runs"] += 1; a["pass"] += x["pass"]; a["hybrid"] += x["frontier"] + x["energy"]; a["frontier"] += x["frontier"]
    a["energy"] += x["energy"]; a["opus"] += x["Opus 5.5"]; a["sonnet"] += x["Sonnet 5.5"]; a["haiku"] += x["Haiku 5.5"]
    a["out"] += t["out"]; a["prompt"] += t["prompt"]; a["missing"] += t["n"] == 0
print()
for c, a in agg.items():
    print(f"{c}: {a['pass']}/{a['runs']} solved | hybrid ${a['hybrid']:.3f} (frontier ${a['frontier']:.3f} + power ${a['energy']:.4f}) | "
          f"same tokens on Opus ${a['opus']:.3f}, Sonnet ${a['sonnet']:.3f}, Haiku ${a['haiku']:.4f} | "
          f"saving vs Opus {100 * (1 - a['hybrid'] / a['opus']) if a['opus'] else 0:.0f}%, vs Sonnet {100 * (1 - a['hybrid'] / a['sonnet']) if a['sonnet'] else 0:.0f}% "
          f"| runs with no token data: {a['missing']}")
json.dump(rows, open(os.path.join(HERE, f"savings-{SET}.json"), "w"), indent=1)
