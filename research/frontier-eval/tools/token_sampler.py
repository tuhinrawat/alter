"""Poll Strata's /metrics every 3 s and append each new request (time, prompt/reused/output tokens) to local-requests.jsonl.
Read-only; stop it by ending the process."""
import json, time, urllib.request, os, sys
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "local-requests.jsonl")
seen = set()
try:
    for l in open(OUT, encoding="utf-8"):
        seen.add(json.loads(l)["id"])
except OSError:
    pass
while True:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/metrics", timeout=10) as r:
            reqs = json.loads(r.read()).get("requests") or []
        with open(OUT, "a", encoding="utf-8") as f:
            for q in reqs:
                if q["id"] not in seen:
                    seen.add(q["id"])
                    f.write(json.dumps({k: q.get(k) for k in ("id", "time", "duration_s", "prompt_tokens", "reused", "output_tokens")}) + "\n")
    except Exception as e:      # noqa: BLE001
        print("sample error", e, file=sys.stderr, flush=True)
    time.sleep(3)
