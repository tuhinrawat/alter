"""pages.py - pages Qwen makes (mockups, designs, reports) shown live in the Preview panel on the right.

show_page  the tool: {"title", "html"} saves the page in <Alter>\\designs and shows it; {"path"} shows a file that is already there.
noticed()  an .html file that a command or write_file just made is shown too, so nothing depends on the model using the tool.
The page is served from its own address (127.0.0.1:8093), apart from Alter's, so its scripts cannot reach Alter's buttons. Only the
page's own folder is served, only web files, and under an unguessable address. A page shows again by itself when its file changes.
"""
import json
import os
import re
import secrets
import threading
import time

import alter_paths as AP
import design
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "designs")                                 # not in the repository (allow-list)
PORT = int(os.environ.get("ALTER_PAGES_PORT", "8093"))
TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon",
         ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf"}
MAX_HTML = 4 << 20
MAX_ASSET = 24 << 20
shown, lock = [], threading.RLock()                                 # newest first: {id, title, path, device, by, at}


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")[:50] or "page"


def show(path, title="", device="", by="chat", private=False):
    """Puts an .html file in the panel; the same file keeps its address. -> its entry"""
    full = os.path.realpath(path)
    if os.path.splitext(full)[1].lower() not in (".html", ".htm") or not os.path.isfile(full):
        raise ValueError(f"{path} is not an .html file on this PC")
    with lock:
        e = next((x for x in shown if os.path.normcase(x["path"]) == os.path.normcase(full)), None)
        if e:
            shown.remove(e)
        else:
            e = {"id": secrets.token_urlsafe(12), "path": full}
        e.update(title=(title or e.get("title") or os.path.splitext(os.path.basename(full))[0])[:80], device=device if device in ("phone", "desktop") else e.get("device") or guess(full), by=by, at=time.time(), private=bool(private or e.get("private")))
        shown.insert(0, e)
        del shown[40:]
    return e


def guess(path):
    """A page that draws a phone, or is made for one, is shown at phone width."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            t = f.read(60000)
    except OSError:
        return "desktop"
    return "phone" if re.search(r"max-width:\s*(3[6-9]\d|4[0-3]\d)px|\bwidth:\s*(36\d|37\d|39\d|41\d|42\d|43\d)px", t) else "desktop"


def save(title, html):
    """The page as a file in designs; the version before is kept next to it."""
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, slug(title) + ".html")
    if os.path.exists(path):
        n = 1
        while os.path.exists(old := f"{path[:-5]}.v{n}.html"):
            n += 1
        os.replace(path, old)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, path)
    return path


def tool(args, by="chat", resolve=None, private=False, on_file=None, key=None, asked=""):
    """-> (text for the model, failed). key: the request it belongs to; asked: its words, for the design review."""
    title, html, path = str(args.get("title") or "").strip(), args.get("html"), str(args.get("path") or "").strip()
    try:
        if args.get("edits") and not (isinstance(html, str) and html.strip()):      # small changes to a page made before
            target = (resolve(path) if resolve else path) if path else os.path.join(DIR, slug(title or "page") + ".html")
            if path and os.path.dirname(os.path.realpath(target)) != os.path.realpath(DIR):
                return "error: edits are for pages made with html. Change this file with the edit tools, then call show_page with its path.", True
            if not os.path.isfile(target):
                return f"error: there is no page called {title!r} yet. Give html, or the title it was made with.", True
            with open(target, encoding="utf-8") as f:
                html = design.edited(f.read(), args["edits"])
            title = title or os.path.basename(target)[:-5]
            if slug(title) + ".html" != os.path.basename(target):
                title = os.path.basename(target)[:-5]
        if isinstance(html, str) and html.strip():
            if len(html.encode()) > MAX_HTML:
                return "error: the page is larger than 4 MB", True
            if "<" not in html:
                return "error: html must be a complete HTML page", True
            path = save(title or "page", html)
        elif path:
            path = resolve(path) if resolve else path
        else:
            return "error: give html (a complete page), edits to a page made before, or the path of an .html file", True
        e = show(path, title, str(args.get("device") or ""), by, private)
        if on_file:
            on_file(e)
    except (ValueError, OSError) as ex:
        return f"error: {ex}", True
    review = ""
    if design.wanted(key, e["path"]):
        try:
            with open(e["path"], encoding="utf-8", errors="replace") as f:
                page = design.inline(f.read(MAX_HTML), os.path.dirname(e["path"]))
            review = "\n\n" + design.review(page, e["path"], e["title"], key, asked, args.get("review_action"))
        except (OSError, ValueError) as ex:
            review = f" It could not be reviewed ({type(ex).__name__})."
    elif by == "chat" and args.get("review") is True and isinstance(html, str) and html.strip():
        from mockup_browser import installed_review
        review = " " + installed_review(html, args.get("review_action"))
    return (f"Shown live in the Preview panel next to the chat ({e['device']} size) and saved as {e['path']}. The person sees it now: do not open it in a browser or repeat its code. "
            "To change it, call show_page again with the same title and edits (a list of {old, new}, each old text exactly as in the page), or the whole new page." + review), False


HTML_PATH = re.compile(r"""["']([A-Za-z]:[\\/][^"'<>|*?\r\n]+?\.html?)["']|([A-Za-z]:[\\/][^\s"'<>|*?]+?\.html?)\b""", re.I)


def noticed(text, since, by="chat", private=False):
    """Shows .html files named in a command or its output that were written since then, or that the command opens."""
    found = []
    for m in HTML_PATH.finditer(text[:400000]):
        p = m.group(1) or m.group(2)
        opens = re.search(r"(Start-Process|Invoke-Item|\bii\b|\bstart\b|explorer(\.exe)?)\s+[\"']?$", text[max(0, m.start() - 40):m.start() + (1 if m.group(1) else 0)], re.I)
        try:
            if os.path.isfile(p) and (opens or os.path.getmtime(p) >= since - 1) and p not in found:
                found.append(p)
        except OSError:
            continue
    for p in found[:3]:
        try:
            show(p, by=by, private=private)
        except ValueError:
            pass
    return found[:3]


def listing():
    """What the panel shows: an address for every page, and when its file last changed."""
    out = []
    with lock:
        rows = [dict(e) for e in shown]
    for e in rows:
        try:
            changed = os.path.getmtime(e["path"])
        except OSError:
            continue
        out.append({"id": e["id"], "title": e["title"], "device": e["device"], "by": e["by"], "at": e["at"], "changed": changed, "path": e["path"],
                    "url": f"http://127.0.0.1:{PORT}/{e['id']}/{quote(os.path.basename(e['path']))}"})
    return out


def content(path, remote=False):
    parts = [unquote(x) for x in urlsplit(path).path.lstrip("/").split("/")]
    with lock:
        e = next((x for x in shown if parts and secrets.compare_digest(x["id"].encode(), parts[0].encode())), None)
    if not e or len(parts) < 2 or any(not p or p in (".", "..") or "/" in p or "\\" in p for p in parts):
        return None
    base = os.path.dirname(e["path"])
    full = os.path.realpath(os.path.join(base, *parts[1:]))
    kind = TYPES.get(os.path.splitext(full)[1].lower())
    if (not kind or not full.startswith(os.path.realpath(base) + os.sep)
            or (kind.startswith("text/html") and full != e["path"])):
        return None
    try:
        with open(full, "rb") as f:
            data = f.read(MAX_ASSET + 1)
    except (OSError, ValueError):
        return None
    if len(data) > MAX_ASSET:
        return None
    web = "" if e.get("private") else "https: "
    policy = (f"default-src 'self' {web}data: blob: 'unsafe-inline' 'unsafe-eval'; "
              "form-action 'none'; object-src 'none'; base-uri 'none'; ")
    if remote:
        # Preview HTML shares the gateway URL, so give it an opaque origin even in its own tab.
        policy += "sandbox allow-scripts; connect-src 'none'; frame-ancestors 'self'; "
    else:
        policy += ("connect-src 'self'; frame-ancestors http://127.0.0.1:8080 http://localhost:8080 "
                   f"{AP.SWITCHER_URL} http://localhost:{AP.SWITCHER_PORT} 'self'; ")
    return data, kind, policy


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return self.send_error(403)
        found = content(self.path)
        if not found:
            return self.send_error(404)
        data, kind, policy = found
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def serve():
    """Starts the page server in the background. -> it, or None when the port is taken"""
    try:
        s = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        return None
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def handle(method, path, q, body):
    if method == "GET" and path == "/pages/list":
        return 200, {"pages": listing()}
    return 404, {"error": "not found"}


if __name__ == "__main__":
    print(json.dumps(listing()))
