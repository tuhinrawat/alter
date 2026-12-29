"""Add (or remove) the richtext add-on in every installed copy of Strata's chat page.

    python apply_ui_patch.py          add it (safe to run again; run after every `strata update`)
    python apply_ui_patch.py --undo   put the page back exactly as Strata shipped it
    python apply_ui_patch.py --status show which copies have it

Strata serves its page files straight from disk with no caching, so a browser refresh picks the change up; no restart.
"""
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import deployment
FILES = ("richtext.js", "richtext-live.js", "richtext-charts.js", "richtext-shell.js", "richtext-terminal.js", "richtext-code.js", "richtext-sidebar.js", "richtext-frontier.js", "richtext-lessons.js", "richtext-turbo.js", "richtext-files.js", "richtext-factcheck.js", "richtext-integrations.js", "richtext-sync.js", "richtext-remote.js", "richtext-mobile.js", "richtext-notify.js", "richtext-appearance.js", "richtext-header.js", "richtext-chatsettings.js", "richtext-computer.js", "richtext-brief.js", "richtext-learned.js", "richtext-replies.js", "richtext-plan.js", "richtext-analytics.js", "richtext-autoapprove.js", "richtext-folder.js", "richtext-composer.js", "richtext-context.js", "richtext-brand.js", "richtext-themes.js", "richtext-fonts.css", "richtext-monitor.css", "richtext.css", "vendor/rt-echarts.min.js", "vendor/rt-hljs.min.js", "vendor/rt-mermaid.min.js")
BACKUP = "index.html.pre-richtext"
CSS_TAG = '<link rel="stylesheet" href="web/richtext.css">'
JS_TAG = '<script src="web/richtext.js"></script>\n<script src="web/richtext-charts.js"></script>\n<script src="web/richtext-live.js"></script>\n<script src="web/richtext-shell.js"></script>\n<script src="web/richtext-terminal.js"></script>\n<script src="web/richtext-code.js"></script>\n<script src="web/richtext-sidebar.js"></script>\n<script src="web/richtext-frontier.js"></script>\n<script src="web/richtext-lessons.js"></script>\n<script src="web/richtext-turbo.js"></script>\n<script src="web/richtext-files.js"></script>\n<script src="web/richtext-factcheck.js"></script>\n<script src="web/richtext-integrations.js"></script>\n<script src="web/richtext-remote.js"></script>\n<script src="web/richtext-mobile.js"></script>\n<script src="web/richtext-notify.js"></script>\n<script src="web/richtext-appearance.js"></script>\n<script src="web/richtext-header.js"></script>\n<script src="web/richtext-chatsettings.js"></script>\n<script src="web/richtext-computer.js"></script>\n<script src="web/richtext-brief.js"></script>\n<script src="web/richtext-learned.js"></script>\n<script src="web/richtext-replies.js"></script>\n<script src="web/richtext-plan.js"></script>\n<script src="web/richtext-analytics.js"></script>\n<script src="web/richtext-autoapprove.js"></script>\n<script src="web/richtext-folder.js"></script>\n<script src="web/richtext-composer.js"></script>\n<script src="web/richtext-context.js"></script>\n<script src="web/richtext-brand.js"></script>\n<script src="web/richtext-themes.js"></script>'


FILES += ("richtext-chapters.js", "richtext-model-visualiser.js", "richtext-design.js")
JS_TAG += '\n<script src="web/richtext-model-visualiser.js"></script>\n<script src="web/richtext-design.js"></script>'
JS_TAG = JS_TAG.replace('<script src="web/richtext-live.js"></script>',
                        '<script src="web/richtext-chapters.js"></script>\n<script src="web/richtext-live.js"></script>')

BUILD_FILE = "richtext-build.js"
JS_TAG = f'<script src="web/{BUILD_FILE}"></script>\n' + JS_TAG

# richtext-sync.js must run before Strata's chat list (chats-ui.js) reads the chats: it goes right after chatstore.js
EARLY_ANCHOR = '<script src="web/chatstore.js"></script>'
EARLY_TAG = '<script src="web/richtext-sync.js"></script>'


ADDON_SCRIPT = re.compile(
    r"""(?:\r?\n)?<script\b[^>]*\bsrc=["']/?web/richtext(?:-[a-z-]+)?\.js(?:\?[^"']*)?["'][^>]*>\s*</script>""",
    re.I,
)
ADDON_STYLE = re.compile(
    r"""(?:\r?\n)?<link\b[^>]*\bhref=["']/?web/richtext\.css(?:\?[^"']*)?["'][^>]*>""",
    re.I,
)
APP_SCRIPT = re.compile(r"""<script\b[^>]*\bsrc=["']/?web/app\.js(?:\?[^"']*)?["'][^>]*>\s*</script>""", re.I)
APP_STYLE = re.compile(r"""<link\b[^>]*\bhref=["']/?web/app\.css(?:\?[^"']*)?["'][^>]*>""", re.I)


def clean_addons(html):
    return ADDON_STYLE.sub("", ADDON_SCRIPT.sub("", html))


def has_workspace(web, html):
    return (CSS_TAG in html and JS_TAG in html
            and (EARLY_ANCHOR not in html or EARLY_TAG in html)
            and all(dest(web, f).is_file() for f in FILES + FONTS + (BUILD_FILE,)))


def with_early(html):
    if EARLY_TAG in html or EARLY_ANCHOR not in html:
        return html
    return html.replace(EARLY_ANCHOR, EARLY_ANCHOR + "\n" + EARLY_TAG, 1)


FONTS = tuple("fonts/" + f.name for f in sorted((HERE / "fonts").glob("*.woff2"))) if (HERE / "fonts").is_dir() else ()


def build_metadata():
    ui_files = [Path(__file__).resolve(), *(HERE / name for name in FILES + FONTS)]
    return {"ui": deployment.revision(HERE, ui_files), "host": deployment.host_revision(HERE.parent)}


def build_script(metadata):
    return f"window.StrataLoadedBuild = {json.dumps(metadata, sort_keys=True)};\n"


def dest(web, f):
    """Where an add-on file goes in Strata's web folder: fonts in web/fonts (Strata serves them at /fonts/), the rest flat."""
    return web / f if f.startswith("fonts/") else web / Path(f).name


MONITOR_ANCHOR = '<link rel="stylesheet" href="/web/tokens.css">'
MONITOR_TAG = '<link rel="stylesheet" href="/web/richtext-monitor.css">'


def patch_monitor(web):
    """Strata's API monitor page gets Alter's fonts (one stylesheet tag after its tokens)."""
    m = web / "monitor.html"
    if not m.is_file():
        return
    html = m.read_text(encoding="utf-8")
    if MONITOR_TAG in html or MONITOR_ANCHOR not in html:
        return
    if not (web / "monitor.html.pre-richtext").exists():
        shutil.copy2(m, web / "monitor.html.pre-richtext")
    m.write_text(html.replace(MONITOR_ANCHOR, MONITOR_ANCHOR + "\n" + MONITOR_TAG, 1), encoding="utf-8", newline="")


def web_dirs():
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Strata" / "components" / "control"]
    found = []
    for r in roots:
        if r.is_dir():
            found += [d / "serve" / "web" for d in sorted(r.iterdir()) if (d / "serve" / "web" / "index.html").is_file()]
    return found


def apply(web: Path, metadata=None) -> str:
    index = web / "index.html"
    html = index.read_text(encoding="utf-8")
    base = clean_addons(html)
    if not APP_STYLE.search(base) or not APP_SCRIPT.search(base):
        return "SKIPPED: page layout changed, anchors not found"
    prepared = APP_STYLE.sub(lambda m: m[0] + "\n" + CSS_TAG, base, count=1)
    prepared = APP_SCRIPT.sub(lambda m: m[0] + "\n" + JS_TAG, prepared, count=1)
    prepared = with_early(prepared)
    stamp = build_script(metadata if metadata is not None else build_metadata())
    if not (web / BACKUP).exists():
        (web / BACKUP).write_text(base, encoding="utf-8", newline="")
    for f in FILES + FONTS:
        d = dest(web, f)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / f, d)
    (web / BUILD_FILE).write_text(stamp, encoding="utf-8", newline="")
    patch_monitor(web)
    if prepared == html:
        return "updated files"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=web,
                                     prefix="index-alter-", suffix=".tmp", delete=False) as file:
        pending = Path(file.name)
        file.write(prepared)
    try:
        pending.replace(index)
    finally:
        pending.unlink(missing_ok=True)
    return "added" if base == html else "repaired"


def undo(web: Path) -> str:
    b = web / BACKUP
    if b.exists():
        shutil.copy2(b, web / "index.html")
        b.unlink()
    else:
        index = web / "index.html"
        html = index.read_text(encoding="utf-8")
        index.write_text(clean_addons(html), encoding="utf-8", newline="")
    for f in FILES + FONTS + (BUILD_FILE,):
        dest(web, f).unlink(missing_ok=True)
    mb = web / "monitor.html.pre-richtext"
    if mb.exists():
        shutil.copy2(mb, web / "monitor.html")
        mb.unlink()
    return "removed"


def main():
    dirs = web_dirs()
    if not dirs:
        print("No Strata control folders found under %LOCALAPPDATA%\\Strata\\components\\control")
        return 1
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    metadata = build_metadata() if mode not in ("--undo", "--status") else None
    failures = 0
    for web in dirs:
        ver = web.parent.parent.name
        if mode == "--undo":
            print(f"{ver}: {undo(web)}")
        elif mode == "--status":
            on = has_workspace(web, (web / "index.html").read_text(encoding="utf-8"))
            print(f"{ver}: {'patched' if on else 'stock'}")
        else:
            result = apply(web, metadata)
            print(f"{ver}: {result}")
            failures += result.startswith("SKIPPED")
    return int(failures == len(dirs))


if __name__ == "__main__":
    sys.exit(main())
