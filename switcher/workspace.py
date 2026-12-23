"""Serve the installed Alter page and send its model API calls to the active engine."""
import http.client
import json
import mimetypes
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit

import model_backend

PREFIX = "/alter/"
SCRIPT = PREFIX + "workspace.js"
READ_ROUTES = {
    "/health", "/metrics", "/mcp", "/config", "/settings", "/slots", "/status",
    "/v1/models", "/v1/trace", "/api/health", "/api/models",
}
WRITE_ROUTES = {
    model_backend.COMPLETIONS, "/v1/images/generations", "/config", "/settings", "/load", "/unload", "/api/cvec",
}
MEDIA = re.compile(r"/v1/images/files/[0-9a-f]{32}")
ASSET = re.compile(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*")
EXTENSIONS = {".js", ".css", ".woff", ".woff2", ".svg", ".json", ".png", ".ico"}
MAX_BODY = 40 * 1024**2
CSP = ("frame-ancestors 'none'; frame-src http://127.0.0.1:* http://localhost:*; "
       "base-uri 'self'; object-src 'none'")

BOOTSTRAP = Path(__file__).with_name("workspace.js")
REPAIR = threading.Lock()


def installed_web(repair=False):
    from apply_ui_patch import apply, has_workspace, web_dirs
    dirs = sorted(web_dirs(), key=lambda p: tuple(int(n) for n in re.findall(r"\d+", p.parent.parent.name)),
                  reverse=True)

    def patched():
        for folder in dirs:
            try:
                if has_workspace(folder, (folder / "index.html").read_text(encoding="utf-8")):
                    return folder
            except OSError:
                continue
        return None

    folder = patched()
    if folder or not repair:
        return folder
    # An engine update may install a stock page. Use the normal patcher once on entry,
    # never while serving individual static files.
    with REPAIR:
        folder = patched()
        if folder:
            return folder
        for candidate in dirs:
            try:
                if not apply(candidate).startswith("SKIPPED"):
                    return candidate
            except OSError:
                continue
    return None


def handles(path):
    return path.startswith(PREFIX) or path in READ_ROUTES or path.startswith("/v1/images/files/") or path.startswith("/web/")


def serve(handler, active):
    target = urlsplit(handler.path)
    if target.netloc or target.scheme or handler.headers.get("Sec-Fetch-Site") == "cross-site":
        return handler._send(403, {"error": "forbidden"})
    path = target.path
    local = path[len(PREFIX) - 1:] if path.startswith(PREFIX) else path
    if handler.command == "GET":
        if path == SCRIPT:
            return handler._send(200, BOOTSTRAP.read_bytes(), "text/javascript; charset=utf-8")
        if local == "/" or local.startswith(("/web/", "/fonts/")):
            return asset(handler, local)
        if local not in READ_ROUTES and not MEDIA.fullmatch(local):
            return handler._send(404, {"error": "not found"})
        body = None
    else:
        origin = handler.headers.get("Origin")
        if (not path.startswith(PREFIX) or local not in WRITE_ROUTES
                or origin != "http://" + handler.headers.get("Host", "")
                or handler.headers.get_content_type() != "application/json"
                or handler.headers.get("Transfer-Encoding")):
            return handler._send(403, {"error": "forbidden"})
        try:
            n = int(handler.headers.get("Content-Length", ""))
        except ValueError:
            return handler._send(400, {"error": "Invalid request length."})
        if not 0 <= n <= MAX_BODY:
            return handler._send(413, {"error": "Request is too large."})
        body = handler.rfile.read(n)
    state = active()
    if state["busy"] and handler.command == "POST":
        return handler._send(409, {"error": {"message": "Switcher is changing engines. Wait until the model is ready."}})
    path = local + ("?" + target.query if target.query else "")
    return upstream(handler, state["engine"], path, body)


def asset(handler, path):
    folder = installed_web(repair=path == "/")
    if not folder:
        return handler._send(503, {"error": "The patched Strata page was not found. Run ui-patch/apply_ui_patch.py."})
    if path == "/":
        html = (folder / "index.html").read_bytes()
        boot = b'<script src="/alter/workspace.js"></script>'
        html = html.replace(b"</head>", boot + b"\n</head>", 1)
        return handler._send(200, html, "text/html; charset=utf-8", extra={"Content-Security-Policy": CSP})
    name = path[5:] if path.startswith("/web/") else path[1:]
    candidate = folder / name
    if (not ASSET.fullmatch(name) or candidate.suffix not in EXTENSIONS or not candidate.is_file()
            or not candidate.resolve().is_relative_to(folder.resolve())):
        return handler._send(404, {"error": "not found"})
    content_type = {".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2"}.get(candidate.suffix)
    return handler._send(200, candidate.read_bytes(), content_type or mimetypes.guess_type(name)[0] or "application/octet-stream")


def upstream(handler, engine, path, body):
    port = model_backend.PORTS[engine]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=900 if body is not None else 8)
    headers = {"Origin": f"http://127.0.0.1:{port}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    authorization = handler.headers.get("Authorization")
    if authorization:
        headers["Authorization"] = authorization
    try:
        try:
            if body is not None and urlsplit(path).path == model_backend.COMPLETIONS:
                request = json.loads(body)
                if not isinstance(request, dict):
                    return handler._send(400, {"error": {"message": "Expected a request object."}})
                # Switcher controls the model. A browser can still hold the previous engine's name.
                request.pop("model", None)
                body = json.dumps(request).encode()
            conn.request(handler.command, path, body=body, headers=headers)
            response = conn.getresponse()
        except ValueError:
            return handler._send(400, {"error": {"message": "Invalid request."}})
        except (OSError, http.client.HTTPException):
            if urlsplit(path).path in ("/health", "/api/health"):
                return handler._send(200, {"status": "offline", "loaded": False})
            return handler._send(503, {"error": {"message": "Load a model in Switcher, then try again."}})
        handler.send_response(response.status)
        for key in ("Content-Type", "Content-Length"):
            value = response.getheader(key)
            if value is not None:
                handler.send_header(key, value)
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        try:
            while chunk := response.read1(65_536):
                handler.wfile.write(chunk)
                handler.wfile.flush()
        except (OSError, http.client.HTTPException):
            pass
    finally:
        conn.close()
