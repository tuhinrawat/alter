"""accounts.py - which websites Alter may use for the person, and what it may do there (/computer/accounts/*, through computer.py).

An account is a site the person added, from the catalog (integrations\\apps.json) or by its address. The person signs in once, in a
plain window of Alter's own browser; what is kept is that browser's signed-in session, not the password.
    read     allow | ask           look at pages
    change   allow | ask | never   fill in, press, draft
Sending, posting and deleting ask every time, whatever is set here (the browser's rules see to that). Kinds, fixed in code:
    money    change is always "never", and no password can be saved
    mail     no password can be saved: it is the way into the person's other accounts
A saved password (normal sites only) is kept in Windows Credential Manager. It can be set and deleted, never read back by the page
or the model; secret_for() hands it only to the browser's own fill-in step, for the exact host it was saved for.
"""
import ipaddress
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

import frontier_keys as keys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CATALOG = os.path.join(ROOT, "integrations", "apps.json")
FILE = os.path.join(ROOT, "accounts.json")                         # not in the repository (allow-list)
CRED = "Strata/account/"
KINDS = ("normal", "mail", "money")
LOG_MAX = 200
lock = threading.RLock()


class AccountError(Exception):
    pass


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def within(host, domain):
    return host == domain or host.endswith("." + domain)


def split(url):
    """-> (scheme, host, port) of an address, or refuses."""
    try:
        u = urlsplit(url if "://" in url else "https://" + url)
        host, port = (u.hostname or "").rstrip(".").lower(), u.port
    except ValueError:
        raise AccountError("that is not a valid address")
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        raise AccountError("give a web address, such as https://example.com")
    return u.scheme, host, port or (443 if u.scheme == "https" else 80)


def is_local(host):
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# ------------------------------------------------------------------ what is kept
def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return {"accounts": d.get("accounts", []), "log": d.get("log", [])}
    except FileNotFoundError:
        return {"accounts": [], "log": []}


def save(d):
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FILE)


def catalog():
    with open(CATALOG, encoding="utf-8") as f:
        return [{"id": slug(n), "name": n, "url": u, "domains": d, "kind": k, "group": g} for g, rows in json.load(f)["apps"].items() for n, u, d, k in rows]


def find(d, aid):
    a = next((a for a in d["accounts"] if a["id"] == aid), None)
    if not a:
        raise AccountError("that account was not added")
    return a


def public(a):
    """An account as the page may see it: whether a password is saved, never the password."""
    return {**{k: v for k, v in a.items() if k != "login_host"}, "password": bool(a.get("login_host")), "can_save_password": a["kind"] == "normal" and a["url"].startswith("https://")}


def note(aid, what):
    with lock:
        d = load()
        a = next((a for a in d["accounts"] if a["id"] == aid), None)
        if a:
            a["used"] = time.time()
        d["log"] = [{"at": time.time(), "account": aid, "what": what[:200]}, *d["log"]][:LOG_MAX]
        save(d)


# ------------------------------------------------------------------ what the browser asks
def for_url(url):
    """The account an address belongs to; the closest match when several do (Gmail and Drive are both google.com). Or None."""
    try:
        _, host, port = split(url)
    except AccountError:
        return None
    best = None
    for a in load()["accounts"]:
        _, home, home_port = split(a["url"])
        if is_local(home):
            fit = 1000 if is_local(host) and port == home_port else 0
        else:
            fit = 500 if host == home else max((len(x) for x in a["domains"] if within(host, x)), default=0)
        if fit and (best is None or fit > best[0]):
            best = (fit, a)
    return best[1] if best else None


def strictest(url):
    """The kind that counts for an address, also when the account was never added: kite.zerodha.com is money either way."""
    try:
        _, host, _ = split(url)
    except AccountError:
        return "normal"
    kinds = {a["kind"] for a in load()["accounts"] if any(within(host, x) for x in a["domains"])}
    rows = [x for x in catalog() if any(within(host, d) for d in x["domains"])]
    exact = [x for x in rows if split(x["url"])[1] == host]          # ads.google.com is money, mail.google.com is mail
    kinds |= {x["kind"] for x in (exact or rows)}
    return next((k for k in ("money", "mail") if k in kinds), "normal")


def permission(url, action):
    """-> allow | ask | never, for action read or change."""
    if action == "change" and strictest(url) == "money":
        return "never"
    a = for_url(url)
    if not a:
        return "ask"
    return a[action] if a.get(action) in ("allow", "ask", "never") else "ask"


TOPIC = {"mail": r"mails?|inbox|calendar|drive|docs?|sheets?", "money": r"portfolio|holdings?|stocks?|shares|funds?|bank|balance|investments?|orders?|broker"}


def mentioned(a, text):
    """Did the person speak of this account? By its name, its address, or what it is for ("my inbox", "my portfolio")."""
    text = text.lower()
    words = set(re.findall(r"[a-z0-9]{3,}", a["name"].lower())) | {d.split(".")[0] for d in a["domains"]}
    words -= {"the", "app", "web", "for", "and", "india", "google", "microsoft", "apple", "live", "office", "cloud", "work", "news", "bank"}      # too common to mean one account
    words.add(split(a["url"])[1])
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text) for w in words) or bool(
        a["kind"] in TOPIC and re.search(r"\b(" + TOPIC[a["kind"]] + r")\b", text))


def local_pairs():
    """(host, port) of the person's own sites on this PC, for browser.allowed_url."""
    out = set()
    for a in load()["accounts"]:
        _, host, port = split(a["url"])
        if is_local(host):
            out |= {(h, port) for h in ("localhost", "127.0.0.1", host)}
    return tuple(out)


def secret_for(aid, url):
    """(user, password) for the browser's fill-in step. Only over https and only on the very host it was saved for."""
    with lock:
        a = find(load(), aid)
    scheme, host, _ = split(url)
    if scheme != "https" or a["kind"] != "normal" or not a.get("login_host") or host != a["login_host"]:
        raise AccountError("no password is saved for this exact site")
    raw = keys.get_cred(CRED + aid)
    if not raw:
        raise AccountError("the saved password is gone from Windows Credential Manager")
    d = json.loads(raw)
    return d["user"], d["password"]


# ------------------------------------------------------------------ what the page asks
def add(body):
    item = next((x for x in catalog() if x["id"] == body.get("id")), None) if body.get("id") else None
    if body.get("id") and not item:
        raise AccountError("that app is not in the list")
    if not item:
        url = str(body.get("url") or "").strip()
        scheme, host, port = split(url)
        if scheme == "http" and not is_local(host):
            raise AccountError("only https sites can be added (http is fine for your own app on localhost)")
        if not is_local(host):
            try:
                ipaddress.ip_address(host)
                raise AccountError("give the site's name, not a number")
            except ValueError:
                pass
        domain = host[4:] if host.startswith("www.") else host
        name = " ".join(str(body.get("name") or "").split())[:60] or (f"{host}:{port}" if is_local(host) else domain)
        item = {"id": slug(f"{name}-{port}" if is_local(host) else name) or slug(domain), "name": name, "url": url if "://" in url else "https://" + url, "domains": [domain], "group": "Added by you",
                "kind": body["kind"] if body.get("kind") in KINDS else "normal"}
        known = strictest(item["url"])                               # a known bank or broker cannot be added as something harmless
        if KINDS.index(known) > KINDS.index(item["kind"]):
            item["kind"] = known
    with lock:
        d = load()
        if any(a["id"] == item["id"] for a in d["accounts"]):
            raise AccountError(f"{item['name']} was already added")
        a = {**item, "read": "allow", "change": "never" if item["kind"] == "money" else "ask", "added": time.time(), "signed_in": None, "used": None, "login_host": ""}
        d["accounts"].append(a)
        save(d)
    return public(a)


def allow(body):
    """Sets what Alter may do at one account."""
    with lock:
        d = load()
        a = find(d, body.get("id"))
        if "read" in body:
            if body["read"] not in ("allow", "ask"):
                raise AccountError("reading is allow or ask")
            a["read"] = body["read"]
        if "change" in body:
            if body["change"] not in ("allow", "ask", "never"):
                raise AccountError("changes are allow, ask or never")
            if a["kind"] == "money" and body["change"] != "never":
                raise AccountError("Alter only reads here: it never trades, pays or moves money")
            a["change"] = body["change"]
        save(d)
        return public(a)


def set_password(body):
    user, password = str(body.get("user") or "").strip(), body.get("password")
    with lock:
        d = load()
        a = find(d, body.get("id"))
        if a["kind"] != "normal":
            raise AccountError("no password is saved for money sites or main email: sign in yourself, and the session is kept")
        scheme, host, _ = split(body.get("login_url") or a["url"])
        if scheme != "https" or not any(within(host, x) for x in a["domains"]):
            raise AccountError("the sign-in page must be an https page of this site")
        if not user or not isinstance(password, str) or not password or len(user) + len(password) > 1000:
            raise AccountError("give both the user name and the password")
        keys.set_cred(CRED + a["id"], json.dumps({"user": user, "password": password}), f"Alter account: {a['name']}")
        a["login_host"] = host
        save(d)
        return public(a)


def drop_password(aid):
    with lock:
        d = load()
        a = find(d, aid)
        keys.delete_cred(CRED + aid)
        a["login_host"] = ""
        save(d)
        return public(a)


def signed_in(aid):
    with lock:
        d = load()
        a = find(d, aid)
        a["signed_in"] = time.time()
        save(d)


# the cookie a site sets only for someone who is signed in. A site that is not here cannot be judged, and the page says so
LOGIN = {"google.com": ("SID",), "linkedin.com": ("li_at",), "x.com": ("auth_token",), "naukri.com": ("nauk_at",), "tradingview.com": ("sessionid",), "zerodha.com": ("enctoken",),
         "indmoney.com": ("refresh_token",), "microsoftonline.com": ("ESTSAUTH", "ESTSAUTHPERSISTENT"), "live.com": ("WLSSC", "MSPAuth"), "github.com": ("user_session",),
         "spotify.com": ("sp_dc",), "amazon.in": ("at-acbin",), "amazon.com": ("at-main",)}


def login_state(a, cookies):
    """-> "yes", "no" or "unknown" (this site shows no sign Alter knows). cookies: [(name, domain)]"""
    first = a["domains"][0] if a["domains"] else ""
    ask = {d: LOGIN[d] for d in a["domains"] if d in LOGIN} if first in LOGIN or first in ("office.com", "youtube.com") else {}       # Prime Video is not signed in because Amazon is
    if not ask:
        return "unknown"
    return "yes" if any(n in names and (c == d or c.endswith("." + d)) for n, c in cookies for d, names in ask.items()) else "no"


def note_logins(cookies):
    with lock:
        d = load()
        for a in d["accounts"]:
            a["login"] = {"state": login_state(a, cookies), "at": time.time()}
        save(d)


def remove(aid):
    """-> (the account, its domains that no other account still uses). The browser then clears those sign-ins."""
    with lock:
        d = load()
        a = find(d, aid)
        keys.delete_cred(CRED + aid)
        d["accounts"] = [x for x in d["accounts"] if x["id"] != aid]
        save(d)
        still = {x for b in d["accounts"] for x in b["domains"]}
    return a, [x for x in a["domains"] if x not in still]


def overview():
    with lock:
        d = load()
    have = {a["id"] for a in d["accounts"]}
    return {"accounts": [public(a) for a in d["accounts"]], "log": d["log"][:50], "catalog": [{**x, "added": x["id"] in have} for x in catalog()]}
