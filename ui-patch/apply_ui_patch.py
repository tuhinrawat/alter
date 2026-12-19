"""Add (or remove) the richtext add-on in every installed copy of Strata's chat page.

    python apply_ui_patch.py          add it (safe to run again; run after every `strata update`)
    python apply_ui_patch.py --undo   put the page back exactly as Strata shipped it
    python apply_ui_patch.py --status show which copies have it

Strata serves its page files straight from disk with no caching, so a browser refresh picks the change up; no restart.
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("richtext.js", "richtext-live.js", "richtext-charts.js", "richtext-shell.js", "richtext-terminal.js", "richtext-code.js", "richtext-sidebar.js", "richtext-frontier.js", "richtext-lessons.js", "richtext-turbo.js", "richtext-files.js", "richtext-factcheck.js", "richtext-integrations.js", "richtext-sync.js", "richtext-remote.js", "richtext-mobile.js", "richtext-notify.js", "richtext.css", "vendor/rt-echarts.min.js", "vendor/rt-hljs.min.js", "vendor/rt-mermaid.min.js")
BACKUP = "index.html.pre-richtext"
CSS_TAG = '<link rel="stylesheet" href="web/richtext.css">'
JS_TAG = '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>'
OLD_TAGS = ['<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>', '<script src="web/richtext.js"></script>\n<script src="web/richtext-live.js"></script>', '<script src="web/richtext.js"></script>']


# richtext-sync.js must run before Strata's chat list (chats-ui.js) reads the chats: it goes right after chatstore.js
EARLY_ANCHOR = '<script src="web/chatstore.js"></script>'
EARLY_TAG = '<script src="web/richtext-sync.js"></script>'


def with_early(html):
    if EARLY_TAG in html or EARLY_ANCHOR not in html:
        return html
    return html.replace(EARLY_ANCHOR, EARLY_ANCHOR + "\n" + EARLY_TAG, 1)


def web_dirs():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Strata" / "components" / "control"]
    found = []
    for r in roots:
        if r.is_dir():
            found += [d / "serve" / "web" for d in sorted(r.iterdir()) if (d / "serve" / "web" / "index.html").is_file()]
    return found


def apply(web: Path) -> str:
    index = web / "index.html"
    html = index.read_text(encoding="utf-8")
    if not (web / BACKUP).exists():
        shutil.copy2(index, web / BACKUP)
    for f in FILES:
        shutil.copy2(HERE / f, web / Path(f).name)
    early = with_early(html)
    if early != html:
        html = early
        index.write_text(html, encoding="utf-8", newline="")
    if JS_TAG in html:
        return "updated files"
    for old_tag in OLD_TAGS:                              # an earlier version of this patch: add the newer scripts
        if old_tag in html:
            index.write_text(html.replace(old_tag, JS_TAG, 1), encoding="utf-8", newline="")
            return "upgraded"
    css_anchor = '<link rel="stylesheet" href="web/app.css">'
    js_anchor = '<script src="web/app.js"></script>'
    if css_anchor not in html or js_anchor not in html:
        return "SKIPPED: page layout changed, anchors not found"
    html = html.replace(css_anchor, css_anchor + "\n" + CSS_TAG, 1).replace(js_anchor, js_anchor + "\n" + JS_TAG, 1)
    index.write_text(html, encoding="utf-8", newline="")
    return "added"


def undo(web: Path) -> str:
    b = web / BACKUP
    if b.exists():
        shutil.copy2(b, web / "index.html")
        b.unlink()
    else:
        index = web / "index.html"
        html = index.read_text(encoding="utf-8")
        index.write_text(html.replace("\n" + CSS_TAG, "").replace("\n" + JS_TAG, "").replace("\n" + EARLY_TAG, ""), encoding="utf-8", newline="")
    for f in FILES:
        (web / Path(f).name).unlink(missing_ok=True)
    return "removed"


def main():
    dirs = web_dirs()
    if not dirs:
        print("No Strata control folders found under %LOCALAPPDATA%\\Strata\\components\\control")
        return 1
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    for web in dirs:
        ver = web.parent.parent.name
        if mode == "--undo":
            print(f"{ver}: {undo(web)}")
        elif mode == "--status":
            on = JS_TAG in (web / "index.html").read_text(encoding="utf-8")
            print(f"{ver}: {'patched' if on else 'stock'}")
        else:
            print(f"{ver}: {apply(web)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
