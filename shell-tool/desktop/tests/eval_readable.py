"""eval_readable.py - the rules for long explanations, before and after: one learning question asked both ways through Alter's chat (as the page
asks), and the reply measured for how easy it is to follow: a summary at the top, length of list points and paragraphs, long sentences,
reference details in the running text, and a "Next steps" ending.

    python -I eval_readable.py [record file]
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_search as S             # noqa: E402

QUESTION = ("Explain from first principles how retrieval-augmented generation (RAG) works, the current practical approaches, and how I would build one "
            "myself. I want to learn it, so be detailed.")
TERMS = ["embedding", "vector", "chunk", "rerank", "BM25", "cosine", "HNSW", "hybrid"]


def measure(t):
    body = re.sub(r"```.*?```", "", t, flags=re.S)
    tail = body.split("Sources")[0] if "Sources" in body else body                 # the running text, before a sources table
    items = re.findall(r"(?m)^\s*(?:[-*]|\d+\.)\s+(.*)$", body)
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip() and not re.match(r"\s*(#|\||[-*] |\d+\. |\$\$)", p)]
    sents = [x for x in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", body)) if x.strip()]
    return {"words": len(body.split()), "summary_on_top": bool(re.search(r"(?i)\bin short\b|tl;dr", t[:700])),
            "next_steps": bool(re.search(r"(?i)next steps", t[-1500:])),
            "avg_item": sum(map(len, items)) // max(1, len(items)), "longest_item": max(map(len, items), default=0),
            "avg_para": sum(map(len, paras)) // max(1, len(paras)), "long_sentences": sum(len(x.split()) > 40 for x in sents),
            "ref_details_in_text": len(re.findall(r"arXiv|\b\d{4}\.\d{4,5}\b|et al\.|\bstars?\b", tail)),
            "terms_explained": sum(1 for w in TERMS if re.search(rf"(?i)\b{w}\w*\b[^.]{{0,12}}(?:\(|—|-|:| is | are | means )", body))}


def main():
    new = S.notes()
    i = new.index(" A long reply (an explanation")
    j = new.index("concrete steps.", i) + len("concrete steps.")
    old = new[:i] + new[j:]
    rows = []
    for side, system in (("before", old), ("after", new)):
        text, tools, secs = S.ask(QUESTION, system)
        r = measure(text)
        r.update(side=side, secs=round(secs), tools=len(tools))
        rows.append(r)
        print(side, json.dumps(r), flush=True)
        if len(sys.argv) > 1:
            with open(sys.argv[1] + f".{side}.md", "w", encoding="utf-8") as f:
                f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
