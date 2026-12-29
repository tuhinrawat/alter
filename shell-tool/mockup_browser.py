"""Review self-contained preview HTML in an isolated Chromium context."""
import json
import os
import subprocess
import sys
from pathlib import Path

VIEWPORTS = {"desktop": (1366, 900), "phone": (390, 844)}
ORIGIN = "https://alter-mockup.invalid/"
POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
          "img-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'; sandbox allow-scripts")
MAX_HTML = 4 << 20


def layout_result(findings, interactive=False):
    issues = []
    action_checked = any("preview_action" in result for result in findings.values())
    for name, result in findings.items():
        problems = [label for key, label in (
            ("overflow_px", "horizontal page overflow"),
            ("script_error", "JavaScript error"),
            ("no_content", "no visible text"),
            ("outside_controls", "controls outside the viewport width"),
        ) if result[key]]
        if result.get("preview_action") is False:
            problems.append("the chosen button did not reveal the expected text")
        if interactive:
            problems.extend(label.replace("_", " ") + " did not pass"
                            for label, ok in result["project_picker"].items() if not ok)
        if problems:
            issues.append(name + ": " + ", ".join(problems))
    return "Browser review (1366px desktop, 390px phone): " + (
        "; ".join(issues) if issues else "checked layout and JavaScript" +
        (" and verified the chosen button interaction" if action_checked else "") + " with no reported issues"
    ) + "."


def inspect(html, screenshot_dir=None, picker=None, action=None):
    from playwright.sync_api import Error, sync_playwright

    if len(html.encode()) > MAX_HTML:
        raise ValueError("Mockup is larger than 4 MB.")
    findings = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(chromium_sandbox=True)
        try:
            for name, (width, height) in VIEWPORTS.items():
                context = browser.new_context(viewport={"width": width, "height": height},
                                              reduced_motion="reduce", accept_downloads=False)
                try:
                    # Fulfill only the top-level mockup. Every other request is aborted.
                    # CSP also blocks outbound connections, forms, and nested documents.
                    page = context.new_page()
                    page.set_default_timeout(1200)
                    errors = []
                    page.on("pageerror", lambda _: errors.append(True))
                    context.route("**/*", lambda route: route.fulfill(
                        status=200, content_type="text/html; charset=utf-8", body=html,
                        headers={"Content-Security-Policy": POLICY}
                    ) if route.request.url == ORIGIN and route.request.is_navigation_request()
                               and route.request.frame == page.main_frame else route.abort())
                    page.goto(ORIGIN, wait_until="domcontentloaded", timeout=3000)
                    result = page.evaluate("""() => {
                        const width = document.documentElement.clientWidth;
                        const controls = [...document.querySelectorAll(
                          'button,input:not([type=hidden]),select,textarea,a[href]')];
                        return {
                          overflow_px: Math.max(0, document.documentElement.scrollWidth - width),
                          outside_controls: controls.filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width && r.height && getComputedStyle(el).visibility === 'visible'
                              && (r.left < -1 || r.right > width + 1);
                          }).length,
                          no_content: !document.body.innerText.trim()
                        };
                    }""")
                    if screenshot_dir is not None:
                        page.screenshot(path=str(screenshot_dir / f"{name}.png"),
                                        animations="disabled", timeout=3500)
                    if picker:
                        result["project_picker"] = picker(page)
                    if action:
                        expected = page.get_by_text(action["expected_text"], exact=True).first
                        result["preview_action"] = False
                        if not expected.is_visible():
                            try:
                                page.get_by_role("button", name=action["button"], exact=True).click()
                                expected.wait_for(state="visible")
                                result["preview_action"] = True
                            except Error:
                                pass
                    result["script_error"] = bool(errors)
                    findings[name] = result
                finally:
                    context.close()
        finally:
            browser.close()
    return findings


def installed_review(html, action=None):
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return "Browser review unavailable. The preview was saved."
    python = Path(local) / "Alter" / "mockup-browser" / "Scripts" / "python.exe"
    if not python.is_file():
        return "Browser review unavailable. The optional mockup browser is not installed. The preview was saved."
    action = {key: action[key].strip() for key in ("button", "expected_text")
              if isinstance(action, dict) and isinstance(action.get(key), str) and 0 < len(action[key].strip()) <= 160}
    request = json.dumps({"html": html, "action": action if len(action) == 2 else None})
    try:
        completed = subprocess.run([str(python), "-I", "-B", __file__], input=request,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   timeout=20, check=True, encoding="utf-8",
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return layout_result(json.loads(completed.stdout))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return "Browser review unavailable. The local browser failed or timed out. The preview was saved."


# ---- the design review: what can be measured in a page, and pictures of it for the model to look at
MEASURE = r"""() => {
  const out = [], phone = innerWidth < 600, W = document.documentElement.clientWidth;
  const say = (kind, text, el) => { if (out.filter(x => x.kind === kind).length < 5) out.push({kind, text, at: name(el)}); };
  const words = el => (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 50);
  const name = el => !el ? '' : el.tagName.toLowerCase() + (el.id ? '#' + el.id : typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/)[0] : '') + (words(el) ? ' "' + words(el) + '"' : '');
  const shown = el => { const r = el.getBoundingClientRect(), c = getComputedStyle(el); return r.width > 1 && r.height > 1 && c.visibility === 'visible' && el.checkVisibility({opacityProperty: true}) && r.right > 0 && r.bottom + scrollY > 0; };
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 1; const pen = canvas.getContext('2d', {willReadFrequently: true});
  const rgba = c => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = c; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const lum = c => { const f = c.slice(0, 3).map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const ground = el => { const layers = []; for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e); if (c.backgroundImage !== 'none' || (e !== document.body && c.position === 'absolute' && !layers.length && rgba(c.backgroundColor)[3] < 1)) return null; const b = rgba(c.backgroundColor); if (b[3]) layers.push(b); if (b[3] === 1) break; }
    return layers.reverse().reduce((under, x) => over(x, under), [255, 255, 255, 1]); };
  if (document.documentElement.scrollWidth > W + 1) {
    const wide = [...document.body.querySelectorAll('*')].filter(e => shown(e) && e.getBoundingClientRect().right > W + 1 && (() => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') return false; return true; })());
    say('overflow', 'the page is ' + (document.documentElement.scrollWidth - W) + 'px wider than the screen', wide[wide.length - 1] || null);
  }
  const tiny = new Set();
  for (const el of document.body.querySelectorAll('*')) {
    if (el.matches('svg[viewBox]') && shown(el)) {
      const box = el.viewBox.baseVal, wide = el.getBoundingClientRect().width;            // drawn as an icon, shown as a poster: its size was never set
      if (box && box.width > 0 && box.width <= 32 && wide > 72 && wide > box.width * 3) say('icon', 'an icon is ' + Math.round(wide) + 'px wide because its size is not set; give it a width and height in CSS', el.parentElement);
    }
    if (el.matches('svg text') && shown(el) && el.textContent.trim()) {
      const px = parseFloat(getComputedStyle(el).fontSize) * Math.abs((el.getScreenCTM() || {a: 1}).a);
      if (px < 9.5 && !tiny.has('svg')) { tiny.add('svg'); out.push({kind: 'small_text', text: 'text in a drawing is only ' + Math.round(px) + 'px', at: '"' + el.textContent.trim().slice(0, 40) + '"'}); }
    }
    if (!shown(el) || el.closest('svg')) continue;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()), c = getComputedStyle(el), r = el.getBoundingClientRect();
    if (own) {
      const size = parseFloat(c.fontSize), bg = ground(el), off = el.closest('[disabled],[aria-disabled=true],[aria-hidden=true]');
      if (bg && !off) { const fg = over(rgba(c.color), bg), a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), large = size >= 24 || (size >= 18.6 && +c.fontWeight >= 700);
        if (ratio < (large ? 3 : 4.5) - .05) say('contrast', 'text contrast is ' + ratio.toFixed(1) + ':1, needs ' + (large ? 3 : 4.5) + ':1', el); }
      if (size < 11.5 && !tiny.has(size)) { tiny.add(size); say('small_text', 'text is only ' + Math.round(size * 10) / 10 + 'px', el); }
      if (c.overflowX === 'hidden' && el.scrollWidth > el.clientWidth + 2 && c.textOverflow !== 'ellipsis') say('cut_text', 'text is cut off at the side', el);
    }
    if (phone && el.matches('button,select,input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range]),[role=button],[role=tab]') && r.height < 36) say('small_target', 'is only ' + Math.round(r.height) + 'px high to tap, needs 44px', el);
    if (el.matches('img') && el.complete && !el.naturalWidth) say('picture', 'a picture does not load', el);
    if (el.matches('img') && !el.hasAttribute('alt')) say('label', 'a picture has no alt text', el);
    if (el.matches('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea') && !(el.labels && el.labels.length) && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby') && !el.title) say('label', 'a field has no label', el);
    if (el.matches('button,a[href]') && !words(el) && !el.querySelector('img[alt]:not([alt=""]),svg[aria-label],title') && !el.title) say('label', 'a button or link has no name', el);
  }
  const h1 = document.querySelectorAll('h1').length, text = document.body.innerText;
  if (!text.trim()) say('empty', 'the page shows no text', null);
  if (h1 !== 1) say('structure', 'the page has ' + h1 + ' h1 headings, needs one', null);
  if (!document.documentElement.lang) say('structure', 'html has no lang', null);
  if (!document.querySelector('meta[name=viewport]')) say('structure', 'the viewport meta tag is missing, so phones show a shrunken page', null);
  const filler = text.match(/lorem ipsum|\[(?:your|insert|placeholder)[^\]]*\]/i);
  if (filler) say('filler', 'placeholder text is left: ' + filler[0], null);
  return {problems: out, text: text.slice(0, 60000), height: document.documentElement.scrollHeight};
}"""
SHOTS = {"desktop": (1366, 900, 1100, 4), "phone": (390, 844, 1300, 3)}   # width and height of the screen, height of one picture, and how many pictures at most


def only_this_page(page, html):
    """The page itself is answered from memory; every other request is aborted."""
    def serve(route):
        q = route.request
        if q.url == ORIGIN and q.is_navigation_request() and q.frame == page.main_frame:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html, headers={"Content-Security-Policy": POLICY})
        else:
            route.abort()
    return serve


def listen(page, errors, blocked):
    page.on("pageerror", lambda e: errors.append(str(e)[:160]))
    page.on("console", lambda m: blocked.append(m.text[:300]) if "Content Security Policy" in m.text else None)


def design_look(html, action=None):
    """-> {view: {problems, text, height, blocked, script_errors, action}, "shots": [{view, part, of, jpeg}]}"""
    import base64
    from playwright.sync_api import Error, sync_playwright

    if len(html.encode()) > MAX_HTML:
        raise ValueError("The page is larger than 4 MB.")
    out = {"shots": []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(chromium_sandbox=True)
        try:
            for view, (width, height, piece, parts) in SHOTS.items():
                context = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce", accept_downloads=False)
                try:
                    page, errors, blocked = context.new_page(), [], []
                    page.set_default_timeout(1500)
                    listen(page, errors, blocked)
                    context.route("**/*", only_this_page(page, html))
                    page.goto(ORIGIN, wait_until="domcontentloaded", timeout=5000)
                    page.wait_for_timeout(350)                                     # scripts that draw the page, first transitions
                    found = page.evaluate(MEASURE)
                    tall = found["height"]
                    n = max(1, min(parts, -(-tall // piece)))
                    if tall > n * piece:                                           # a long page: the pictures are spread from its top to its end
                        tops = [round(i * (tall - piece) / max(1, n - 1)) for i in range(n)]
                    else:
                        tops = [i * piece for i in range(n)]
                    for i, top in enumerate(tops):
                        clip = {"x": 0, "y": top, "width": width, "height": max(1, min(piece, tall - top))}
                        shot = page.screenshot(type="jpeg", quality=82, full_page=True, clip=clip, animations="disabled", timeout=5000)
                        out["shots"].append({"view": view, "part": i + 1, "of": n, "jpeg": base64.b64encode(shot).decode()})
                    if action:
                        expected = page.get_by_text(action["expected_text"], exact=True).first
                        found["action"] = False
                        if not expected.is_visible():
                            try:
                                page.get_by_role("button", name=action["button"], exact=True).first.click()
                                expected.wait_for(state="visible")
                                found["action"] = True
                            except Error:
                                pass
                    out[view] = {**found, "script_errors": errors[:3], "blocked": blocked[:5]}
                finally:
                    context.close()
        finally:
            browser.close()
    return out


def clean_action(action):
    a = {key: action[key].strip() for key in ("button", "expected_text")
         if isinstance(action, dict) and isinstance(action.get(key), str) and 0 < len(action[key].strip()) <= 160}
    return a if len(a) == 2 else None


def browser_python():
    local = os.environ.get("LOCALAPPDATA")
    path = Path(local) / "Alter" / "mockup-browser" / "Scripts" / "python.exe" if local else None
    return path if path and path.is_file() else None


def installed_look(html, action=None):
    """design_look() in the optional mockup browser. -> its result, or None when there is no browser or it failed"""
    python = browser_python()
    if not python:
        return None
    try:
        done = subprocess.run([str(python), "-I", "-B", __file__], input=json.dumps({"design": True, "html": html, "action": clean_action(action)}),
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=40, check=True, encoding="utf-8",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


if __name__ == "__main__":
    request = json.loads(sys.stdin.buffer.read(6 * MAX_HTML + 4096))
    print(json.dumps((design_look if request.get("design") else inspect)(request["html"], action=request["action"])))
