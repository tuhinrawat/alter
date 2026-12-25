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


if __name__ == "__main__":
    request = json.loads(sys.stdin.buffer.read(6 * MAX_HTML + 4096))
    print(json.dumps(inspect(request["html"], action=request["action"])))
