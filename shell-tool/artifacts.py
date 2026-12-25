"""Links for files produced by Alter's tools. Requests supply an ID, never a filesystem path."""
import json
import os
from pathlib import Path
import re
import secrets
import threading


INDEX = Path(__file__).resolve().parents[1] / "reports" / ".alter-artifacts.json"
MAX_ENTRIES = 1000
MAX_BYTES = 32 * 1024**2
ID = re.compile(r"[0-9a-f]{32}")
LOCK = threading.Lock()
FILE_TYPES = {
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg", ".png", ".gif", ".jpg", ".jpeg", ".webp",
    ".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md", ".markdown", ".csv", ".tsv", ".py", ".ts", ".tsx",
    ".jsx", ".xml", ".yaml", ".yml", ".zip",
}


def load():
    try:
        with INDEX.open(encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def record(path, *, title="", preview=False, private=True):
    try:
        path = Path(path).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in FILE_TYPES or path.stat().st_size > MAX_BYTES:
            return None
        row = {"path": str(path), "name": path.name, "title": str(title)[:120],
               "preview": bool(preview) and path.suffix.lower() in {".html", ".htm"},
               "private": bool(private)}
        with LOCK:
            items = load()
            same = next((k for k, v in items.items() if v.get("path") == row["path"]), None)
            key = same or secrets.token_hex(16)
            if same:
                old = items.pop(same)
                row["private"] = row["private"] or old.get("private", False)
                row["preview"] = row["preview"] or old.get("preview", False)
                row["title"] = row["title"] or old.get("title", "")
            items[key] = row
            INDEX.parent.mkdir(parents=True, exist_ok=True)
            pending = INDEX.with_suffix(".tmp")
            pending.write_text(json.dumps(dict(list(items.items())[-MAX_ENTRIES:])), encoding="utf-8")
            pending.replace(INDEX)
        return {"id": key, **{k: row[k] for k in ("name", "title", "preview")}}
    except (OSError, ValueError, TypeError):
        return None


def lookup(key):
    if not isinstance(key, str) or not ID.fullmatch(key):
        return None
    with LOCK:
        row = load().get(key)
    if not row:
        return None
    try:
        path = Path(row["path"])
        if (path.resolve(strict=True) != path or not path.is_file()
                or path.suffix.lower() not in FILE_TYPES or path.stat().st_size > MAX_BYTES):
            return None
        return row
    except (OSError, ValueError, KeyError):
        return None


def download(key):
    row = lookup(key)
    if not row:
        return None
    try:
        with open(row["path"], "rb") as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) <= MAX_BYTES:
            return data, row["name"]
    except OSError:
        pass
    return None
