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
MAX_WHOLE = 5000
MAX_LINES = 400
# fields only the person fills in
PRIVATE_FIELD = re.compile(r"one-time-code|cc-|current-password|new-password", re.I)
PRIVATE_NAME = re.compile(r"\b(otp|one[- ]time|passcode|password|pin|cvv|cvc|card number|totp|2fa|verification code|aadhaar|pan number)\b", re.I)


# what is drawn instead of written: charts, pictures, maps. The outermost of nested ones, big enough to hold something.
DRAWINGS = """(() => { const big = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width >= 140 && r.height >= 80 && s.visibility !== 'hidden' && s.display !== 'none'; };
    let all = [...document.querySelectorAll('canvas,svg,img,video')].filter(big);
    // chart libraries lay several canvases over each other: one drawing, as large as what holds them
    const held = new Map(); for (const e of all) { let h = e; for (let p = e.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) { const a = e.getBoundingClientRect(), b = p.getBoundingClientRect();
        if (p !== document.body && b.width * b.height < 2.2 * a.width * a.height && all.filter((x) => p.contains(x)).length > 1) h = p; } held.set(h, e); }
    all = [...held.keys()].filter((e, i, l) => !l.some((o) => o !== e && o.contains(e))).slice(0, 12); window.__alterDrawings = all;
    return all.map((e, i) => { const r = e.getBoundingClientRect(); return {id: 'd' + (i + 1), what: held.get(e).tagName.toLowerCase() === 'img' ? 'picture' : 'drawing', name: (e.getAttribute('aria-label') || e.getAttribute('alt') || e.title || '').trim().slice(0, 100), size: Math.round(r.width) + ' x ' + Math.round(r.height)}; }); })()"""


SAID = r"""(() => {
  const tagged = [...document.querySelectorAll('[data-pre-plain-text]')];
  if (!tagged.length) return [];
  const h = innerHeight;
  return tagged.filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.bottom > 0 && r.top < h; })
    .map(e => { const pre = (e.getAttribute('data-pre-plain-text') || '').trim(), t = (e.innerText || '').trim().replace(/\n\d{1,2}:\d{2}(\s?[ap]\.?m\.?)?$/i, '');
                return (pre + ' ' + t.replace(/\s+/g, ' ')).slice(0, 1500); })
    .slice(-150);
})()"""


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
    return [program(), f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--restore-last-session", "--hide-crash-restore-bubble",
            "--window-size=1360,960"]


def sign_in(url, local=()):
    """A normal browser window on Alter's profile, for the person. -> the process; it ends when the window is closed.
    While that window is open, another site becomes a tab in it, and the new process ends at once."""
    allowed_url(url, local)
    return subprocess.Popen([*common_args(), url])


def ask_to_close(p):
    """The same as the person closing the window's X: the browser may still ask about something unsaved."""
    import ctypes
    from ctypes import wintypes as wt
    user = ctypes.WinDLL("user32")
    found, proc = [], ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    user.EnumWindows.argtypes = [proc, wt.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user.IsWindowVisible.argtypes = [wt.HWND]
    user.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]

    def look(h, _):
        pid, name = wt.DWORD(), ctypes.create_unicode_buffer(64)
        user.GetWindowThreadProcessId(h, ctypes.byref(pid))
        user.GetClassNameW(h, name, 64)
        if pid.value == p.pid and name.value == "Chrome_WidgetWin_1" and user.IsWindowVisible(h):
            found.append(h)
        return True
    user.EnumWindows(proc(look), 0)
    for h in found:
        user.PostMessageW(h, 0x10, 0, 0)                              # WM_CLOSE
    return len(found)


class Browser:
    def __init__(self, local=(), profile=None, headless=False, minimized=False, startup_log=None):
        self.local, self.ids, self.waiting, self.lock = tuple(local), itertools.count(1), {}, threading.Lock()
        self.session = self.target = None
        self.refs, self.snap, self.refused, self.dialog = {}, 0, "", ""
        args = common_args()
        if profile:
            args[1] = f"--user-data-dir={profile}"
        if startup_log is not None:
            args.append("--enable-logging=stderr")
        r1, w1 = os.pipe()                                         # Alter -> browser
        r2, w2 = os.pipe()                                         # browser -> Alter
        executable = os.path.basename(args[0])
        try:
            theirs = [msvcrt.get_osfhandle(r1), msvcrt.get_osfhandle(w2)]
            for h in theirs:
                os.set_handle_inheritable(h, True)
            si = subprocess.STARTUPINFO(lpAttributeList={"handle_list": theirs})
            self.p = subprocess.Popen([*args, "--remote-debugging-pipe", f"--remote-debugging-io-pipes={theirs[0]},{theirs[1]}",
                                       *(["--headless=new"] if headless else []), "--no-startup-window" if minimized else "about:blank", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling"], startupinfo=si, close_fds=True, stderr=startup_log)
        except OSError as error:
            os.close(w1)
            os.close(r2)
            raise BrowserError("start", f"Could not launch {executable}: {error}") from error
        finally:
            os.close(r1)
            os.close(w2)
        self.out, self.inp = os.fdopen(w1, "wb", 0), os.fdopen(r2, "rb", 0)
        self.todo = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._handle, daemon=True).start()
        stage = "DevTools handshake"
        try:
            self.call("Browser.getVersion", timeout=30)
            stage = "tab setup"
            self.call("Browser.setDownloadBehavior", behavior="deny")
            # minimized: no window at the start, then one that is already minimized, so it never comes to the front
            self._attach(self.call("Target.createTarget", url="about:blank", **({"newWindow": True, "background": True, "windowState": "minimized"} if minimized else {}))["targetId"])
            self.tidy()
        except BrowserError as error:
            exit_code = self.p.poll()
            if exit_code is None and error.code == "closed":
                try:
                    exit_code = self.p.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            self.close()
            process = f" (exit code {exit_code})" if exit_code is not None else ""
            hint = " If Alter's sign-in window is open, close it first." if not profile else ""
            raise BrowserError("start", f"{executable} failed during {stage}{process}: {error}.{hint}") from error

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

    def tabs(self):
        return [t["targetId"] for t in self.call("Target.getTargets")["targetInfos"] if t["type"] == "page"]

    def tidy(self):
        """Closes every tab but Alter's own. The browser brings back its last session at each start, because sign-ins that last only for a
        session would be lost otherwise; the tabs of that session would pile up."""
        for t in self.tabs():
            if t != self.target:
                try:
                    self.call("Target.closeTarget", timeout=5, targetId=t)
                except BrowserError as e:
                    if e.code == "closed":
                        raise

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

    # A chat site's messages on screen, each with its sender: WhatsApp Web tags every message "[10:32, 12/20/2026] Name: " even where the
    # page shows the name only on the first message of a run. Media without text have no tag and are left out.
    SAID_MAX = 150

    def read(self):
        """-> {url, title, lines: [{ref, role, name, value, states, can}], more, dialog, snap, said}. Only the latest read's refs can be used."""
        frame = self.page("Page.getFrameTree")["frameTree"]["frame"]
        nodes = self.page("Accessibility.getFullAXTree", 30)["nodes"]
        self.snap += 1
        self.refs, lines, more, whole = {}, [], 0, []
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
            if len(whole) < MAX_WHOLE:                                # for gather: long paragraphs uncut, and where links lead
                v = (n.get("value") or {}).get("value")
                whole.append((role, name[:6000] + (f" = {str(v)[:300]}" if v not in (None, "") else ""), str(props.get("url") or "") if role == "link" else ""))
            if len(lines) >= MAX_LINES:
                more += 1
                shown.add(n["nodeId"])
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
        self.drawings = self.page("Runtime.evaluate", returnByValue=True, expression=DRAWINGS)["result"].get("value") or []
        try:                                                          # chat messages with their sender, from the site's own tags
            said = self.page("Runtime.evaluate", returnByValue=True, expression=SAID)["result"].get("value") or []
        except BrowserError:
            said = []
        identity = self.page("Runtime.evaluate", expression="[location.href, document.title]", returnByValue=True)["result"].get("value")
        current = self.page("Page.getFrameTree")["frameTree"]["frame"]
        if not identity or any(frame.get(k) != current.get(k) for k in ("id", "loaderId", "url", "urlFragment")):
            self.refs.clear()
            raise BrowserError("stale", "the page changed while it was being read; read it again")
        return {"drawings": self.drawings, "url": identity[0], "title": identity[1],
                "lines": lines, "whole": whole, "more": more, "dialog": self.dialog, "snap": self.snap, "said": said}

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

    def cookie_names(self):
        """[(name, domain)] of the cookies that still count. Their contents are never handed on."""
        now = time.time()
        return [(c["name"], c["domain"].lstrip(".")) for c in self.call("Storage.getCookies")["cookies"] if c.get("session") or c.get("expires", 0) > now]

    def forget(self, domains):
        """Signs out of sites by deleting their cookies and stored data from Alter's profile. -> how many cookies"""
        gone = [c for c in self.call("Storage.getCookies")["cookies"] if any(c["domain"].lstrip(".") == d or c["domain"].endswith("." + d) for d in domains)]
        for c in gone:
            self.page("Network.deleteCookies", name=c["name"], domain=c["domain"], path=c["path"])
        for host in {c["domain"].lstrip(".") for c in gone} | set(domains):
            self.page("Storage.clearDataForOrigin", origin=f"https://{host}", storageTypes="all")
        return len(gone)

    def picture(self, path):
        with open(path, "wb") as f:
            f.write(self.shot())

    # ---------------------------------------------------------------- by sight: what is drawn, not written (sight.py)
    def size(self):
        return self.page("Runtime.evaluate", expression="[innerWidth, innerHeight]", returnByValue=True)["result"]["value"]

    def shot(self, around=None):
        """The visible part of the page as PNG; around=(fx, fy): only the surroundings of that point, with it in the middle."""
        if not around:
            return base64.b64decode(self.page("Page.captureScreenshot", 30, format="png")["data"])
        w, h = self.size()
        sx, sy = self.page("Runtime.evaluate", expression="[scrollX, scrollY]", returnByValue=True)["result"]["value"]
        clip = {"x": sx + around[0] * w - 130, "y": sy + around[1] * h - 80, "width": 260, "height": 160, "scale": 2}
        return base64.b64decode(self.page("Page.captureScreenshot", 30, format="png", clip=clip)["data"])

    def drawing(self, n):
        """One drawing of the page, whole and sharp, wherever it is on the page. It is scrolled into view, because many are only
        drawn then. -> (png, its place in the visible part: x, y, width, height as fractions)"""
        box = self.page("Runtime.evaluate", returnByValue=True, expression=f"""(() => {{ const e = (window.__alterDrawings || [])[{int(n)}]; if (!e || !e.isConnected) return null;
            e.scrollIntoView({{block: 'center', inline: 'center', behavior: 'instant'}}); const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, scrollX, scrollY, innerWidth, innerHeight]; }})()""")["result"].get("value")
        if not box:
            raise BrowserError("stale", "that drawing is no longer on the page; read it again")
        self.ready(3)
        x, y, w, h, sx, sy, vw, vh = box
        pad = 6
        clip = {"x": max(0, sx + x - pad), "y": max(0, sy + y - pad), "width": w + 2 * pad, "height": h + 2 * pad, "scale": max(0.5, min(2.0, 1400 / max(w, h)))}
        png = base64.b64decode(self.page("Page.captureScreenshot", 30, format="png", clip=clip, captureBeyondViewport=True)["data"])
        return png, ((clip["x"] - sx) / vw, (clip["y"] - sy) / vh, clip["width"] / vw, clip["height"] / vh)

    def at(self, fx, fy):
        """What the page itself has at a point of the picture: the control there with its own name, or just a drawing."""
        return self.page("Runtime.evaluate", returnByValue=True, expression="""((fx, fy) => { const e = document.elementFromPoint(fx * innerWidth, fy * innerHeight); if (!e) return null;
            const c = e.closest('a[href],button,input,select,textarea,[role=button],[role=link],[role=tab],[role=menuitem],[onclick]'), k = c || e, f = k.form || (c && k.closest('form')), a = e.closest('a[href]');
            return {url: location.href, tag: e.tagName.toLowerCase(), control: !!c, name: c ? (k.getAttribute('aria-label') || k.innerText || k.value || k.title || '').trim().replace(/\\s+/g, ' ').slice(0, 120) : '',
                    role: c ? (k.getAttribute('role') || {a: 'link', button: 'button'}[k.tagName.toLowerCase()] || k.tagName.toLowerCase()) : 'picture', href: a ? a.href : '', type: (k.type || '').toLowerCase(),
                    frame: e.tagName === 'IFRAME', submits: !!(f && f.method !== 'get' && /^(submit|image)$/.test(k.type || '')), folds: k.hasAttribute('aria-expanded'), label: '', search: false}; })"""
                         + f"({json.dumps(fx)}, {json.dumps(fy)})")["result"].get("value")

    def click_at(self, fx, fy, expected):
        """A click at a point, only if the page still has there what was approved. Alter's page gets it, not the person's mouse."""
        if self.at(fx, fy) != expected:
            raise BrowserError("changed", "the page is no longer what was approved; look again")
        w, h = self.size()
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.page("Input.dispatchMouseEvent", type=kind, x=fx * w, y=fy * h, button="none" if kind == "mouseMoved" else "left", clickCount=0 if kind == "mouseMoved" else 1)
        self.ready(8)

    def scroll(self, way):
        """-> whether the page moved"""
        js = "(() => { const b = scrollY; scrollBy({top: %s * innerHeight * 0.85, behavior: 'instant'}); return scrollY !== b; })()" % (1 if way == "down" else -1)
        moved = self.page("Runtime.evaluate", expression=js, returnByValue=True)["result"]["value"]
        self.ready(4)
        return moved

    # one step through a long list: what is shown now, then on by most of a screen, then until something new is there
    STEP = r"""(async (up, tries) => {
      const big = [...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 40 && e.clientHeight > 200 && e.clientWidth > 250 && /auto|scroll|overlay/.test(getComputedStyle(e).overflowY));
      const marked = big.filter(e => e.querySelector('[data-pre-plain-text]'));
      const area = e => e.clientHeight * e.clientWidth, pane = (marked.length ? marked : big).sort((a, b) => area(b) - area(a))[0] || document.scrollingElement;
      const look = () => {
        const tagged = [...pane.querySelectorAll('[data-pre-plain-text]')];
        if (tagged.length) return tagged.map(e => { const pre = e.getAttribute('data-pre-plain-text') || '', t = (e.innerText || '').trim(), box = e.closest('[data-id]'); return [box ? box.getAttribute('data-id') : pre + t, (pre + t.replace(/\n\d{1,2}:\d{2}(\s?[ap]m)?$/i, '')).trim()]; });
        let list = pane, best = 0; for (const e of [pane, ...pane.querySelectorAll('*')]) { const n = e.children.length; if (n > best && e.clientHeight > pane.clientHeight * 0.5) { best = n; list = e; } }
        return [...list.children].map(e => { const t = (e.innerText || '').trim(); return [e.getAttribute('data-id') || e.id || t, t]; }).filter(x => x[1]);
      };
      const rows = look(), was = rows.map(r => r[0]).join('|'), top = pane.scrollTop, high = pane.scrollHeight;
      const older = [...pane.querySelectorAll('button,[role=button]')].find(b => /older messages|load more|show more|see more/i.test(b.innerText || '') && (b.innerText || '').length < 120);
      pane.scrollTop = up ? Math.max(0, top - pane.clientHeight * 0.85) : top + pane.clientHeight * 0.85;
      if (older && (up ? top < 200 : true)) older.click();
      const edge = () => up ? pane.scrollTop < 2 : pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2;
      let moved = false;
      // more is loaded at the edge, which can take a while; on the way there a moment is enough for a list that draws only what is visible
      for (let i = 0; i < (edge() ? tries : 2); i++) { await new Promise(r => setTimeout(r, 60)); if (look().map(r => r[0]).join('|') !== was) { moved = true; break; } }
      return JSON.stringify({rows, moved, edge: edge()});
    })(%s, %d)"""

    def collect(self, up, enough, stop, tell, limit=1800, most=200000):
        """Walks through the largest scrolling part of the page and keeps every row once, in order. enough(row text) ends it. -> (rows, why it ended)"""
        have, order, still, gaps, end, told = {}, [], 0, 0, time.monotonic() + limit, 0.0
        while True:
            d = json.loads(self.page("Runtime.evaluate", 40, expression=self.STEP % ("true" if up else "false", 25 if still < 2 else 100), awaitPromise=True, returnByValue=True)["result"].get("value") or "{}")
            new = [(k, t) for k, t in d.get("rows") or [] if k not in have]
            gaps += bool(have and new and len(new) == len(d["rows"]))     # nothing in common with what was there: something in between was missed
            for k, t in new:
                have[k] = t
            order = [k for k, _ in new] + order if up else order + [k for k, _ in new]
            if time.monotonic() - told > 4:
                told = time.monotonic()
                tell(len(order), have[order[0 if up else -1]] if order else "")
            if any(enough(t) for _, t in new):
                why = "reached the day that was asked for"
            elif stop():
                why = "stopped by the person"
            elif len(order) >= most:
                why = f"stopped at {most:,} rows"
            elif time.monotonic() > end:
                why = f"stopped after {limit // 60} minutes"
            else:
                still = 0 if new or d.get("moved") or not d.get("edge") else still + 1
                if still < 5:
                    continue
                why = "reached the end of what the page gives"
            return [have[k] for k in order], why + (f", but rows may be missing in {gaps} place{'s' if gaps > 1 else ''}" if gaps else "")

    def close(self):
        try:
            if self.session:
                self.tidy()
                self.page("Page.navigate", 5, url="about:blank")    # what is open now is what the next start brings back
        except BrowserError:
            pass
        if self.p.poll() is None:
            try:
                self.call("Browser.close", timeout=5)               # the proper way out: the sign-ins are written to disk
                self.p.wait(10)
            except (BrowserError, subprocess.TimeoutExpired):
                self.p.kill()
                self.p.wait(10)
        for f in (self.out, self.inp):
            try:
                f.close()
            except OSError:
                pass
