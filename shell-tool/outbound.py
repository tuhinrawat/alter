"""outbound.py - the lock on what Qwen sends to the internet through its tools (web search, page reading, every online connector).

mcp_launch.py asks here before each call. Nothing is held up as long as a chat has seen nothing private. Once it has read one of the
person's accounts or apps, a call goes through only if it says nothing beyond the person's own words; otherwise the person gets a card
with the exact text. Whatever the chat's state, an exact figure, address or code that was read from an account needs that card too.
When it is not known what the chat has seen (the host just started, an old page is open), it counts as private.
"""
import json
import re
import threading
import time

CHAT_KNOWN_S = 6 * 3600
MAX_KEPT = 4000
lock = threading.Lock()
state = {"private": None, "words": set(), "at": 0.0}                # None: not known
kept = {}                                                            # exact things read from accounts: token -> when
# words that say nothing about anybody: a search may add these to what the person asked
PLAIN = set("""a about after all also an and any are as at be been before best between both but by can compare compared comparison could current date day days definition did difference do does doing done each
 else english example examples explain explained explanation facts few find first for from full get give guide had has have help here how i if in india indian info information into is it its just know last
 latest learn least less like list live make many me mean meaning means month months more most much my near need new news next no not now number of official on one online only or other our out over overview
 page please price prices question rate rates read really recent result results review reviews same search see should show site so some source sources still such summary than that the their them then there
 these they thing this those time times to today tomorrow top tutorial two under up update updated updates us use used using value vs want was way we web website week weeks well were what when where which
 while who why will with without work world would year years yesterday you your 2024 2025 2026 2027 january february march april may june july august september october november december jan feb mar apr jun
 jul aug sep sept oct nov dec http https www com org net io html""".split())
STRONG = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b\d[\d,]*\.?\d*\b|\b(?=\w*\d)(?=\w*[A-Za-z])\w{5,}\b")


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") else w


def words(text):
    """The telling words of a text: names, numbers, terms."""
    out = set()
    for w in re.findall(r"[^\W_]+(?:[.,]\d+)*", text.lower()):
        w = w.replace(",", "")
        if w not in PLAIN and (len(w) > 2 or w.isdigit() and len(w) > 1):
            out.add(stem(w))
    return out


def strong(text):
    """Exact things that point at one account: addresses, codes, figures of four digits or more (years do not count)."""
    out = set()
    for t in STRONG.findall(text):
        n = re.sub(r"[,.]", "", t)
        if "@" in t or not n.isdigit() or (len(n) >= 4 and not re.fullmatch(r"(19|20)\d\d", n)):
            out.add(t.lower().replace(",", "").rstrip("."))
    return out


def said(text, private):
    """From the page, with every message: the person's own words in this chat, and whether the chat holds something private."""
    with lock:
        state.update(words=words(text), private=private if isinstance(private, bool) else None, at=time.time())


def remember(text):
    """A tool has just read something private, in the reply that is being written now."""
    now = time.time()
    with lock:
        state["private"] = True
        for t in strong(text):
            kept[t] = now
        while len(kept) > MAX_KEPT:
            kept.pop(next(iter(kept)))


def holds_private():
    with lock:
        return state["private"] is not False or time.time() - state["at"] > CHAT_KNOWN_S


def foreign(text, *, code_request=None):
    """What a text says that the person did not say. Empty: nothing private can be in it."""
    with lock:
        known = set(state["words"]) if code_request is None else words(code_request)
        exact = {t for t in strong(text) if t in kept and not words(t) <= known}
    return sorted((words(text) - known if code_request is not None or holds_private() else set()) | exact)


def flat(args):
    """The text in a tool's arguments, also inside lists and objects."""
    if isinstance(args, dict):
        return "\n".join(flat(v) for v in args.values())
    if isinstance(args, (list, tuple)):
        return "\n".join(flat(v) for v in args)
    return "" if args is None or isinstance(args, bool) else str(args)


def check(body, ask, *, code_request=None):
    """One call of an online tool. ask(text, why, call_id) shows the card. -> (allowed, what to tell the model)"""
    name, tool, args = str(body.get("server") or "?"), str(body.get("tool") or "?"), body.get("arguments") or {}
    more = foreign(flat(args), code_request=code_request)
    if not more:
        return True, ""
    shown = flat(args) if len(args) == 1 else json.dumps(args, ensure_ascii=False, indent=1)
    context = ("Code can read your project files. This request includes terms you did not enter: " if code_request is not None
               else "This chat has seen something from your accounts or apps. Not in your own words: ")
    d = ask(f"{tool} at {name}:\n{shown[:6000]}", context + ", ".join(more[:12]) + (" ..." if len(more) > 12 else ""), str(body.get("call_id")))
    if d == "allow":
        return True, ""
    return False, ("The person did not allow this to be sent, because it could carry private information. Do not try it another way. Go on without it, or ask with a search that uses only the person's own words."
                   if d in ("deny", "repeat") else "This was not sent: nobody answered the question in time, or the reply was stopped.")
