"""browser.py - Alter's own browser: the installed Chrome (or Edge) with a profile of its own, never the person's everyday one.

sign_in()  opens a plain window WITHOUT any remote control, so the person signs in and Alter cannot see what is typed.
Browser    the controlled browser, over a private pipe (no port that other programs could use): open, read, click, type, picture.
           Pages are read through the accessibility tree, that is what is really shown, not the raw source.
Always refused here, whatever the caller says: addresses that are not http(s), Alter's own pages (the approval buttons live
there), other devices on the home network, downloads, and typing into password, one-time-code and card fields.
Standard library only.
"""
import base64
import ipaddress
import itertools
import json
import msvcrt
import os
import queue
import re
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROFILE = os.path.join(ROOT, "browser-profile")                   # sign-ins live here; not in the repository (allow-list)
PROGRAMS = [os.path.join(os.environ.get(v, ""), p) for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")
            for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
ALTER_PORTS = {8080, 8090, 8091, 8092, 8095}
MAX_LINES = 400
# fields only the person fills in
PRIVATE_FIELD = re.compile(r"one-time-code|cc-|current-password|new-password", re.I)
PRIVATE_NAME = re.compile(r"\b(otp|one[- ]time|passcode|password|pin|cvv|cvc|card number|totp|2fa|verification code|aadhaar|pan number)\b", re.I)


class BrowserError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def program():
    p = next((p for p in PROGRAMS if os.path.isabs(p) and os.path.exists(p)), None)
    if not p:
        raise BrowserError("noprogram", "neither Chrome nor Edge is installed")
    return p


def allowed_url(url, local=()):
    """-> the host, or refuses. `local`: the (host, port) pairs on this PC the person added, such as their own app on localhost."""
    try:
        u = urlsplit(url)
        host, port = (u.hostname or "").rstrip(".").lower(), u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise BrowserError("url", "that is not a valid address")
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        raise BrowserError("url", "only plain http and https addresses can be opened")
    try:
        ips = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            ips = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        except OSError:
            raise BrowserError("url", f"{host} was not found")
    if any(not ip.is_global for ip in ips):
        loop = all(ip.is_loopback for ip in ips)
        if not loop or port in ALTER_PORTS or (host, port) not in set(local):
            raise BrowserError("url", f"{host}:{port} is on this PC or the home network and was not added by the person")
    return host


def common_args():
    return [program(), f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--restore-last-session", "--hide-crash-restore-bubble"]


def sign_in(url, local=()):
    """A normal browser window on Alter's profile, for the person. -> the process; it ends when the window is closed."""
    allowed_url(url, local)
    return subprocess.Popen([*common_args(), "--new-window", url])


class Browser:
    def __init__(self, local=(), profile=None, headless=False):
        self.local, self.ids, self.waiting, self.lock = tuple(local), itertools.count(1), {}, threading.Lock()
        self.session = self.target = None
        self.refs, self.snap, self.refused, self.dialog = {}, 0, "", ""
        r1, w1 = os.pipe()                                         # Alter -> browser
        r2, w2 = os.pipe()                                         # browser -> Alter
        theirs = [msvcrt.get_osfhandle(r1), msvcrt.get_osfhandle(w2)]
        for h in theirs:
            os.set_handle_inheritable(h, True)
        si = subprocess.STARTUPINFO(lpAttributeList={"handle_list": theirs})
        args = common_args()
        if profile:
            args[1] = f"--user-data-dir={profile}"
        self.p = subprocess.Popen([*args, "--remote-debugging-pipe", f"--remote-debugging-io-pipes={theirs[0]},{theirs[1]}",
                                   *(["--headless=new"] if headless else []), "about:blank"], startupinfo=si, close_fds=True)
        os.close(r1)
        os.close(w2)
        self.out, self.inp = os.fdopen(w1, "wb", 0), os.fdopen(r2, "rb", 0)
        self.todo = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._handle, daemon=True).start()
        try:
            self.call("Browser.getVersion", timeout=30)
            self.call("Browser.setDownloadBehavior", behavior="deny")
            self._attach(self.call("Target.createTarget", url="about:blank")["targetId"])
        except BrowserError:
            self.close()
            raise BrowserError("start", "Alter's browser did not start; if its sign-in window is open, close that first")

    # ---------------------------------------------------------------- the pipe
    def _read(self):
        buf = b""
        while True:
            try:
                part = self.inp.read(65536)
            except (OSError, ValueError):
                part = b""
            if not part:
                break
            buf += part
            *whole, buf = buf.split(b"\0")
            for raw in whole:
                m = json.loads(raw)
                if "id" in m:
                    q = self.waiting.pop(m["id"], None)
                    if q:
                        q.put(m)
                else:
                    self.todo.put(m)
        self.todo.put(None)
        for q in list(self.waiting.values()):
            q.put(None)

    def _send(self, method, session, params, q=None):
        with self.lock:
            n = next(self.ids)
            if q:
                self.waiting[n] = q
            try:
                self.out.write(json.dumps({"id": n, "method": method, "params": params, **({"sessionId": session} if session else {})}).encode() + b"\0")
            except (OSError, ValueError):
                self.waiting.pop(n, None)
                raise BrowserError("closed", "Alter's browser was closed")
        return n

    def call(self, method, session=None, timeout=20, **params):
        q = queue.Queue()
        n = self._send(method, session, params, q)
        try:
            m = q.get(timeout=timeout)
        except queue.Empty:
            self.waiting.pop(n, None)
            raise BrowserError("slow", "the page did not answer in time")
        if m is None:
            raise BrowserError("closed", "Alter's browser was closed")
        if "error" in m:
            raise BrowserError("page", m["error"].get("message", "the browser refused that"))
        return m["result"]

    def page(self, method, timeout=20, **params):
        return self.call(method, self.session, timeout, **params)

    def _handle(self):
        """Requests are judged here, so a redirect, a frame or a script cannot reach what an address could not."""
        while (m := self.todo.get()) is not None:
            p, s = m.get("params", {}), m.get("sessionId")
            try:
                if m["method"] == "Fetch.requestPaused":
                    try:
                        allowed_url(p["request"]["url"], self.local)
                        self._send("Fetch.continueRequest", s, {"requestId": p["requestId"]})
                    except BrowserError as e:
                        if p.get("resourceType") == "Document" and p.get("frameId") == self.target:      # a frame is just left empty
                            self.refused = str(e)
                        self._send("Fetch.failRequest", s, {"requestId": p["requestId"], "errorReason": "BlockedByClient"})
                elif m["method"] == "Page.javascriptDialogOpening":   # never accepted: it could confirm something
                    self.dialog = str(p.get("message") or "")[:300]
                    self._send("Page.handleJavaScriptDialog", s, {"accept": False})
                elif m["method"] == "Target.attachedToTarget":
                    self._prepare(p["sessionId"])
            except BrowserError:
                pass

    def _prepare(self, session):
        for method, params in (("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document"}] + [
                {"urlPattern": f"*://{h}*"} for h in ("localhost", "127.", "[", "0.", "10.", "192.168.", "172.", "169.254.")]}),
                ("Page.enable", {}), ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}),
                ("Runtime.runIfWaitingForDebugger", {})):
            self._send(method, session, params)

    def _attach(self, target):
        self.target = target
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self._prepare(self.session)
        self.page("Accessibility.enable")

    # ---------------------------------------------------------------- what can be done
    def open(self, url):
        allowed_url(url, self.local)
        self.refused = self.dialog = ""
        r = self.page("Page.navigate", 45, url=url)
        self.ready()
        if self.refused:
            raise BrowserError("url", self.refused)
        if r.get("errorText"):
            raise BrowserError("page", f"the page did not open ({r['errorText']})")

    def ready(self, limit=15):
        """Until the page is loaded and its text has stopped growing."""
        end, last = time.monotonic() + limit, None
        while time.monotonic() < end:
            try:
                now = self.page("Runtime.evaluate", expression="[document.readyState, location.href, document.body ? document.body.innerText.length : 0].join()",
                                returnByValue=True)["result"].get("value")
            except BrowserError as e:
                if e.code == "closed":
                    raise
                now = None                                          # between two pages
            if now and now == last and not now.startswith("loading"):
                return
            last = now
            time.sleep(0.25)

    def url(self):
        return self.page("Runtime.evaluate", expression="location.href", returnByValue=True)["result"].get("value") or ""

    def read(self):
        """-> {url, title, lines: [{ref, role, name, value, states, can}], more, dialog, snap}. Only the latest read's refs can be used."""
        nodes = self.page("Accessibility.getFullAXTree", 30)["nodes"]
        self.snap += 1
        self.refs, lines, more = {}, [], 0
        by, shown = {n["nodeId"]: n for n in nodes}, set()
        for n in nodes:
            if n.get("ignored"):
                continue
            role, name = (n.get("role") or {}).get("value") or "", " ".join(str((n.get("name") or {}).get("value") or "").split())
            props = {p["name"]: (p.get("value") or {}).get("value") for p in n.get("properties", [])}
            control = role in ("link", "button", "textbox", "searchbox", "combobox", "checkbox", "radio", "switch", "tab", "menuitem", "option", "slider", "spinbutton")
            if not control:
                parent = by.get(n.get("parentId"))
                while parent is not None and parent.get("ignored"):
                    parent = by.get(parent.get("parentId"))
                if role not in ("heading", "StaticText", "image", "cell", "gridcell", "alert", "status") or not name:
                    continue
                if parent is not None and parent["nodeId"] in shown:    # the text of something that is already listed
                    shown.add(n["nodeId"])
                    continue
            if len(lines) >= MAX_LINES:
                more += 1
                continue
            shown.add(n["nodeId"])
            value = (n.get("value") or {}).get("value")
            x = {"ref": "", "role": role, "name": name[:300], "value": None if value is None else str(value)[:300],
                 "states": [k for k in ("checked", "selected", "expanded", "disabled") if props.get(k) not in (None, False, "false")], "can": []}
            if control and n.get("backendDOMNodeId") and not props.get("disabled"):
                x["ref"] = f"p{self.snap}e{len(self.refs) + 1}"
                typing = role in ("textbox", "searchbox", "spinbutton") or (role == "combobox" and props.get("editable"))
                x["can"] = ["type"] if typing else ["click"]
                self.refs[x["ref"]] = (n["backendDOMNodeId"], role, name)
            lines.append(x)
        return {"url": self.url(), "title": self.page("Runtime.evaluate", expression="document.title", returnByValue=True)["result"].get("value") or "",
                "lines": lines, "more": more, "dialog": self.dialog, "snap": self.snap}

    def _element(self, ref, role, name):
        """The element behind a ref, only if it still is what the person approved."""
        if ref not in self.refs:
            raise BrowserError("stale", "that is from an older look at the page; read it again")
        node = self.refs[ref][0]
        try:
            n = self.page("Accessibility.getPartialAXTree", backendNodeId=node, fetchRelatives=False)["nodes"][0]
            obj = self.page("DOM.resolveNode", backendNodeId=node)["object"]["objectId"]
        except (BrowserError, IndexError) as e:
            if getattr(e, "code", "") == "closed":
                raise
            raise BrowserError("stale", "that is no longer on the page; read it again")
        now = ((n.get("role") or {}).get("value") or "", " ".join(str((n.get("name") or {}).get("value") or "").split()))
        if now != (role, name) and (now[0], now[1][:300]) != (role, name):
            raise BrowserError("changed", f"it is no longer what was approved (now {now[0]} {now[1][:80]!r})")
        return obj

    def _on(self, obj, body, *args):
        r = self.page("Runtime.callFunctionOn", objectId=obj, functionDeclaration=body, arguments=[{"value": a} for a in args], returnByValue=True, userGesture=True)
        if r.get("exceptionDetails"):
            raise BrowserError("page", "the page reported an error")
        return r["result"].get("value")

    def about(self, ref, role, name):
        """What a control really is, for the rules: where a link goes, the kind of field, the form it belongs to."""
        return self._on(self._element(ref, role, name), """function () {
            const a = this.closest('a[href]'), f = this.form || this.closest('form');
            return {href: a ? a.href : '', tag: this.tagName.toLowerCase(), type: (this.type || '').toLowerCase(), auto: this.autocomplete || '',
                    label: [this.name, this.id, this.placeholder, this.getAttribute('aria-label')].join(' '),
                    submits: !!(f && f.method !== 'get' && /^(submit|image)$/.test(this.type || '')), folds: this.hasAttribute('aria-expanded'), search: !!(f && (f.getAttribute('role') === 'search' || f.method === 'get'))}; }""")

    def click(self, ref, role, name):
        self._on(self._element(ref, role, name), "function () { this.scrollIntoView({block: 'center'}); this.click(); }")
        self.ready(8)

    def type(self, ref, role, name, text):
        a = self.about(ref, role, name)
        if a["type"] == "password" or PRIVATE_FIELD.search(a["auto"]) or PRIVATE_NAME.search(f"{name} {a['label']}"):
            raise BrowserError("private", "passwords, codes and card details are only filled in by the person")
        obj = self._element(ref, role, name)
        self._on(obj, "function () { this.scrollIntoView({block: 'center'}); this.focus(); if (this.select) this.select(); else getSelection().selectAllChildren(this); }")
        self.page("Input.insertText", text=text)
        now = self._on(obj, "function () { return 'value' in this ? this.value : this.innerText; }")
        return now == text

    def enter(self):
        for kind in ("rawKeyDown", "char", "keyUp"):
            self.page("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r" if kind == "char" else "")
        self.ready(10)

    def fill_login(self, secret):
        """Fills the sign-in form of the page that is open. secret(url) -> (user, password), or refuses the address; the values go
        straight into the page and are in no answer, log or error. Pressing the button is a step of its own. -> what was filled in"""
        user, password = secret(self.url())
        r = self.page("Runtime.evaluate", returnByValue=False, expression="""(() => { const seen = (e) => e.offsetParent !== null && !e.disabled;
            const p = [...document.querySelectorAll('input[type=password]')].filter(seen); return p.length === 1 ? p[0] : null; })()""")["result"]
        if r.get("subtype") == "null" or not r.get("objectId"):
            raise BrowserError("page", "there is no single password field on this page")
        put = """function (user, password) { const set = (e, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, v);
                e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); };
            const all = [...(this.form || document).querySelectorAll('input')].filter((e) => e.offsetParent !== null && /^(text|email|tel|)$/.test(e.type));
            const before = all.filter((e) => e.compareDocumentPosition(this) & Node.DOCUMENT_POSITION_FOLLOWING); const u = before[before.length - 1];
            if (u) set(u, user); set(this, password); this.focus(); return !!u; }"""
        both = self._on(r["objectId"], put, user, password)
        return "user name and password" if both else "password"

    def forget(self, domains):
        """Signs out of sites by deleting their cookies and stored data from Alter's profile. -> how many cookies"""
        gone = [c for c in self.call("Storage.getCookies")["cookies"] if any(c["domain"].lstrip(".") == d or c["domain"].endswith("." + d) for d in domains)]
        for c in gone:
            self.page("Network.deleteCookies", name=c["name"], domain=c["domain"], path=c["path"])
        for host in {c["domain"].lstrip(".") for c in gone} | set(domains):
            self.page("Storage.clearDataForOrigin", origin=f"https://{host}", storageTypes="all")
        return len(gone)

    def picture(self, path):
        data = self.page("Page.captureScreenshot", 30, format="png")["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))

    def close(self):
        try:
            self.call("Browser.close", timeout=5)                   # the proper way out: the sign-ins are written to disk
            self.p.wait(10)
        except (BrowserError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait(10)
        for f in (self.out, self.inp):
            try:
                f.close()
            except OSError:
                pass
