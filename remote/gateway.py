"""gateway.py - Alter Remote: one private address for Strata, the terminal / Code mode host and the switcher.

Listens on 127.0.0.1:8095 only. Tailscale ("tailscale serve") publishes it inside YOUR tailnet as
https://<this-pc>.<tailnet>.ts.net with a real certificate; it is never on the public internet (no Funnel).

Every request must carry the Tailscale identity header that `tailscale serve` adds (Tailscale-User-Login), and that login
must be in allowed.json (the PC owner's, written by setup). Requests are then passed on as if they came from this PC:
    /th/...        -> terminal host 127.0.0.1:8092 (terminal, approvals, Code mode, frontier, integrations, chat sync)
    /switcher/...  -> model switcher 127.0.0.1:8091 (its page and /api)
    everything else-> Strata 127.0.0.1:8080 (the chat page, /v1, /metrics ...)
Responses are streamed as they arrive (chat tokens, long tool calls). Standard library only.
"""
import http.client
import json
import os
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8095
# Test mode (python gateway.py --test): port 8096, and a request without the Tailscale header counts as the test login.
# Only for checking the gateway from this PC's own browser; `tailscale serve` never points at 8096.
TEST = "--test" in sys.argv
TEST_LOGIN = "selftest@example.invalid"
if TEST:
    PORT = 8096
ALLOWED = os.path.join(HERE, "allowed.json")
LOG = os.path.join(HERE, "gateway.log")
sys.path.insert(0, os.path.dirname(HERE))
import alter_paths as AP  # noqa: E402
UP = {"strata": ("127.0.0.1", 8080), "th": ("127.0.0.1", 8092), "switcher": ("127.0.0.1", AP.SWITCHER_PORT)}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
       "upgrade", "host", "origin", "referer", "content-length", "accept-encoding"}
APP = os.path.join(HERE, "app")              # home-screen app files: manifest, icons, service worker, offline page
APP_TYPES = {".webmanifest": "application/manifest+json", ".png": "image/png", ".js": "text/javascript; charset=utf-8",
             ".woff2": "font/woff2",
             ".html": "text/html; charset=utf-8"}
TAILNET_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ts\.net(?::443)?", re.I)
TEST_HOST = re.compile(r"(?:localhost|127\.0\.0\.1):[0-9]{1,5}", re.I)
ID_HEADERS = ("Tailscale-User-Login", "Tailscale-User-Name", "Tailscale-User-Profile-Pic", "Tailscale-Headers-Info")
_allowed = {"mtime": None, "logins": set()}


def log(line):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def allowed_logins():
    try:
        m = os.path.getmtime(ALLOWED)
        if m != _allowed["mtime"]:
            _allowed["logins"] = {x.lower() for x in json.load(open(ALLOWED, encoding="utf-8")).get("logins", [])}
            _allowed["mtime"] = m
    except (OSError, ValueError):
        _allowed["logins"] = set()
    return _allowed["logins"]


def preview_policy(policy, host):
    """Allow only the authenticated saved-preview route on the same gateway."""
    if policy.strip() != "frame-src 'none'":
        return policy
    if TAILNET_HOST.fullmatch(host):
        origin = f"https://{host}"
    elif TEST and TEST_HOST.fullmatch(host):
        origin = f"http://{host}"
    else:
        return policy
    return f"frame-src {origin}/th/pages/content/"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _deny(self, code, msg):
        data = json.dumps({"error": msg}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _route(self):
        path = self.path
        if path == "/switcher":
            return "switcher", "/"
        if path.startswith("/switcher/"):
            return "switcher", path[len("/switcher"):]
        if path == "/th" or path.startswith("/th/"):
            return "th", path[len("/th"):] or "/"
        return "strata", path

    def _handle(self):
        login = (self.headers.get("Tailscale-User-Login") or (TEST_LOGIN if TEST else "")).lower()
        if TEST and login != TEST_LOGIN:
            return self._deny(403, "test gateway")
        if self.client_address[0] != "127.0.0.1" or not login or login not in allowed_logins():
            log(f"refused {self.command} {self.path} from {self.client_address[0]} login={login or '-'}")
            return self._deny(403, "This Strata is private. Open it from a device signed in to the owner's Tailscale account.")
        if self.path.startswith("/_app/"):
            return self._app_file(self.path[len("/_app/"):].split("?")[0])
        which, path = self._route()
        host, port = UP[which]
        n = int(self.headers.get("Content-Length") or 0)
        if n > (40 << 20):
            return self._deny(413, "too large")
        body = self.rfile.read(n) if n else None
        h = {k: v for k, v in self.headers.items() if k.lower() not in HOP and k not in ID_HEADERS}
        h["Host"] = f"{host}:{port}"
        if which == "strata":
            if self.headers.get("Origin"):
                h["Origin"] = "http://127.0.0.1:8080"
        elif which == "th":
            h["Origin"] = "http://127.0.0.1:8080"           # the terminal host serves only Strata's page
        elif which == "switcher" and self.command == "POST":
            h["X-Strata-Switcher"] = "1"
        h["X-Strata-Remote"] = login
        if body is not None:
            h["Content-Length"] = str(len(body))
        try:
            c = http.client.HTTPConnection(host, port, timeout=900)
            c.request(self.command, path, body=body, headers=h)
            r = c.getresponse()
        except (OSError, http.client.HTTPException) as e:
            return self._deny(502, f"{which} is not answering: {e}")
        rewrite = which == "switcher" and path in ("/", "/index.html") and r.status == 200
        self.send_response(r.status, r.reason)
        for k, v in r.getheaders():
            kl = k.lower()
            if (kl in HOP and kl != "content-length") or kl in ("server", "date") or kl.startswith("access-control-"):
                continue
            if rewrite and kl == "content-length":
                continue
            if (which == "strata" and urlsplit(path).path == "/" and r.status == 200
                    and kl == "content-security-policy"):
                v = preview_policy(v, self.headers.get("Host", ""))
            self.send_header(k, v)
        if rewrite:
            data = r.read().replace(b'"/api/', b'"/switcher/api/').replace(b"'/api/", b"'/switcher/api/")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            c.close()
            return
        length = r.getheader("Content-Length")
        if length is None and self.command != "HEAD" and r.status not in (204, 304):
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while True:
                chunk = r.read1(65536) if self.command != "HEAD" else b""
                if not chunk:
                    break
                if length is None:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                else:
                    self.wfile.write(chunk)
                self.wfile.flush()
            if length is None and self.command != "HEAD" and r.status not in (204, 304):
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, socket.timeout):
            self.close_connection = True
        finally:
            c.close()

    def _app_file(self, name):
        ext = os.path.splitext(name)[1]
        f = os.path.join(APP, name)
        if "/" in name or "\\" in name or ".." in name or ext not in APP_TYPES or not os.path.isfile(f):
            return self._deny(404, "not found")
        data = open(f, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", APP_TYPES[ext])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        if name == "sw.js":
            self.send_header("Service-Worker-Allowed", "/")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _handle


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 256       # a phone opens ~20 connections at once; the default 5 made Windows refuse some (502s)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == "__main__":
    log(f"gateway starting on 127.0.0.1:{PORT}")
    try:
        Server(("127.0.0.1", PORT), Handler).serve_forever()
    except OSError as e:
        log(f"could not start: {e}")
        sys.exit(1)
