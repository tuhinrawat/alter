"""agent_tools.py - the file tools of Strata's Code mode, confined to one project folder.

Every path is resolved (symlinks and .. included) and must stay inside the project root; anything else is refused.
Reading, listing and searching run without asking. Edits are exact text replacements (the model quotes the text it
replaces, which must occur once) and, like whole-file writes, come with a unified diff for the person to approve.
"""
import difflib
import fnmatch
import hashlib
import os
import re
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build",
             ".next", ".idea", ".vs", "target", ".gradle", ".strata-checkpoints"}
MAX_READ_LINES, MAX_READ_BYTES = 2000, 400_000
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ToolError(Exception):
    pass


def resolve(root, path):
    """The absolute path of `path` inside `root`, or ToolError."""
    root = os.path.realpath(root)
    p = path or "."
    full = os.path.realpath(p if os.path.isabs(p) else os.path.join(root, p))
    try:
        inside = os.path.commonpath([root, full]) == root
    except ValueError:            # another drive
        inside = False
    if not inside:
        raise ToolError(f"{path} is outside the project folder {root}; only files inside it can be used")
    return full


def rel(root, full):
    r = os.path.relpath(full, os.path.realpath(root))
    return "." if r == "." else r.replace("\\", "/")


def read_text(full):
    with open(full, "rb") as f:
        raw = f.read(MAX_READ_BYTES + 1)
    if b"\x00" in raw[:8000]:
        raise ToolError("this looks like a binary file, not text")
    for enc in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc), len(raw) > MAX_READ_BYTES
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), len(raw) > MAX_READ_BYTES


# ---------------------------------------------------------------- read-only
def list_files(root, path=".", pattern=None, max_entries=400):
    base = resolve(root, path)
    if not os.path.isdir(base):
        raise ToolError(f"{path} is not a folder")
    out, total = [], 0
    for d, dirs, files in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith(".strata"))
        for name in sorted(files):
            r = rel(root, os.path.join(d, name))
            if pattern and not (fnmatch.fnmatch(r, pattern) or fnmatch.fnmatch(name, pattern)):
                continue
            total += 1
            if len(out) < max_entries:
                try:
                    size = os.path.getsize(os.path.join(d, name))
                except OSError:
                    size = 0
                out.append(f"{r}  ({size:,} bytes)")
    if not out:
        return "(no files match)"
    more = f"\n... and {total - len(out)} more; narrow it with path or pattern" if total > len(out) else ""
    return "\n".join(out) + more + f"\n[{total} file(s); folders like .git and node_modules are skipped]"


def file_revision(full, text):
    identity = os.path.normcase(full) + "\0" + text
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


@dataclass
class FileRead:
    full: str
    path: str
    start: int
    rows: list[str]
    footer: str
    revision: str | None

    def display(self):
        return ("\n".join(self.rows) or "(empty file)") + self.footer


def read_source(root, path, offset=1, limit=None, *, versioned=False, revision=None):
    full = resolve(root, path)
    if not os.path.isfile(full):
        raise ToolError(f"{path} is not a file")
    text, cut = read_text(full)
    current = file_revision(full, text) if versioned or revision is not None else None
    if revision is not None and revision != current:
        raise ToolError("this file reference is stale or belongs to another file or worktree; read the current file without revision")
    lines = text.splitlines()
    start = max(1, int(offset or 1))
    n = min(int(limit or MAX_READ_LINES), MAX_READ_LINES)
    part = lines[start - 1:start - 1 + n]
    rows = [f"{i:>5}\t{line}" for i, line in enumerate(part, start)]
    tail = ""
    if start - 1 + n < len(lines):
        tail = f"\n[lines {start}-{start + len(part) - 1} of {len(lines)}; read on with offset={start + len(part)}]"
    elif cut:
        tail = "\n[the file is larger than 400 KB; only its start was read]"
    return FileRead(full, rel(root, full), start, rows, tail, current)


def read_file(root, path, offset=1, limit=None):
    return read_source(root, path, offset, limit).display()


def search(root, pattern, path=".", glob=None, max_hits=200):
    base = resolve(root, path)
    rg = shutil.which("rg")
    hits = []
    if rg:
        cmd = [rg, "-n", "--no-heading", "--color", "never", "-S", "--max-columns", "300", "-e", pattern]
        for d in SKIP_DIRS:
            cmd += ["-g", f"!{d}/"]
        if glob:
            cmd += ["-g", glob]
        cmd.append(base)
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=NO_WINDOW)
        for line in p.stdout.splitlines():
            if len(hits) >= max_hits:
                break
            hits.append(line.replace(os.path.realpath(root) + os.sep, "").replace("\\", "/"))
    else:
        try:
            rx = re.compile(pattern, 0 if any(c.isupper() for c in pattern) else re.I)
        except re.error as e:
            raise ToolError(f"bad pattern: {e}")
        for d, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for name in files:
                full = os.path.join(d, name)
                r = rel(root, full)
                if glob and not (fnmatch.fnmatch(name, glob) or fnmatch.fnmatch(r, glob)):
                    continue
                try:
                    text, _ = read_text(full)
                except (ToolError, OSError):
                    continue
                for i, line in enumerate(text.splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{r}:{i}:{line[:300]}")
                        if len(hits) >= max_hits:
                            break
                if len(hits) >= max_hits:
                    break
    if not hits:
        return "(no matches)"
    return "\n".join(hits) + (f"\n[stopped at {max_hits} matches; narrow the search]" if len(hits) >= max_hits else "")


def project_search(root, query, mode):
    """Find literal matches the read-only Files viewer can open."""
    query = query.strip()
    if not query or len(query) > 200 or any(c in query for c in "\x00\r\n"):
        raise ToolError("Enter a search term of 1 to 200 characters on one line.")
    if mode not in ("name", "text"):
        raise ToolError("Choose Contents or File names.")
    root = os.path.realpath(root)
    match = re.compile(re.escape(query), re.IGNORECASE).search
    expires = time.monotonic() + 5
    hits, errors = [], []
    shortened = 0

    def info(path):
        try:
            st = os.lstat(path)
        except OSError as error:
            errors.append(error)
            return None
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return None
        return st

    def result(limit=None):
        return {"matches": hits, "limit": limit, "shortened": shortened, "unreadable": len(errors)}

    for folder, dirs, names in os.walk(root, onerror=errors.append):
        try:
            resolve(root, folder)
        except ToolError:
            dirs.clear()
            continue
        if time.monotonic() >= expires:
            return result("time")
        dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS and not name.startswith(".")
                         and info(os.path.join(folder, name)) is not None)
        for name in sorted(names):
            if time.monotonic() >= expires:
                return result("time")
            if name.startswith(".") or (mode == "name" and not match(name)):
                continue
            full = os.path.join(folder, name)
            st = info(full)
            if st is None or not stat.S_ISREG(st.st_mode):
                continue
            path = rel(root, full)
            if mode == "name":
                hits.append({"path": path})
            else:
                try:
                    text, cut = read_text(resolve(root, full))
                except ToolError:
                    continue
                except OSError as error:
                    errors.append(error)
                    continue
                shortened += cut
                for i, line in enumerate(text.split("\n"), 1):
                    found = match(line)
                    if found:
                        start = max(0, found.start() - 60)
                        end = min(len(line), max(start + 250, found.end()))
                        hits.append({"path": path, "line": i,
                                     "snippet": ("…" if start else "") + line[start:end].strip() + ("…" if end < len(line) else "")})
                        if len(hits) >= 100:
                            break
            if len(hits) >= 100:
                return result("matches")
    return result()


# ---------------------------------------------------------------- changes (prepared here, applied after approval)
def diff_text(path, old, new):
    d = difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{path}", f"b/{path}", lineterm="", n=3)
    return "\n".join(d)


def prepare_edit(root, path, old_text, new_text, replace_all=False):
    full = resolve(root, path)
    if not os.path.isfile(full):
        raise ToolError(f"{path} does not exist; use write_file to create a file")
    text, cut = read_text(full)
    if cut:
        raise ToolError("the file is too large to edit safely here")
    if not old_text:
        raise ToolError("old_text is empty; quote the exact text to replace")
    n = text.count(old_text)
    if n == 0:
        # a common slip: the file uses \r\n
        if "\r\n" in text and text.count(old_text.replace("\n", "\r\n")):
            old_text, new_text = old_text.replace("\n", "\r\n"), new_text.replace("\n", "\r\n")
            n = text.count(old_text)
    if n == 0:
        raise ToolError("old_text was not found in the file. Read the file again and copy the exact text, including spaces "
                        "and indentation (without the line numbers read_file adds)")
    if n > 1 and not replace_all:
        raise ToolError(f"old_text occurs {n} times; quote more surrounding lines so it is unique, or set replace_all")
    new = text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1)
    r = rel(root, full)
    return {"full": full, "path": r, "old": text, "new": new, "diff": diff_text(r, text, new), "created": False}


def prepare_write(root, path, content):
    full = resolve(root, path)
    if os.path.isdir(full):
        raise ToolError(f"{path} is a folder")
    old = ""
    if os.path.isfile(full):
        old, cut = read_text(full)
        if cut:
            raise ToolError("the existing file is too large to overwrite safely here")
    r = rel(root, full)
    return {"full": full, "path": r, "old": old, "new": content, "diff": diff_text(r, old, content), "created": not os.path.exists(full)}


def apply_change(ch, checkpoint_dir=None):
    """Write the prepared change; first keep a copy of the old file for Undo (Phase 2 shows it)."""
    if checkpoint_dir and not ch["created"]:
        os.makedirs(checkpoint_dir, exist_ok=True)
        import time
        safe = ch["path"].replace("/", "__")
        with open(os.path.join(checkpoint_dir, f"{int(time.time() * 1000)}__{safe}"), "w", encoding="utf-8", newline="") as f:
            f.write(ch["old"])
    os.makedirs(os.path.dirname(ch["full"]), exist_ok=True)
    with open(ch["full"], "w", encoding="utf-8", newline="") as f:
        f.write(ch["new"])
    added = sum(1 for l in ch["diff"].splitlines() if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in ch["diff"].splitlines() if l.startswith("-") and not l.startswith("---"))
    return f"{'Created' if ch['created'] else 'Edited'} {ch['path']} (+{added} -{removed} lines)."


# ---------------------------------------------------------------- project facts
def git_info(root):
    if not shutil.which("git"):
        return None
    try:
        p = subprocess.run(["git", "-C", root, "status", "--porcelain=v1", "-b"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=15, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    lines = p.stdout.splitlines()
    head = lines[0][3:] if lines and lines[0].startswith("## ") else ""
    return {"branch": head.split("...")[0], "changed": len(lines) - 1, "files": [l[3:] for l in lines[1:21]]}


def instructions(root):
    for name in ("STRATA.md", "CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md"):
        f = os.path.join(root, name)
        if os.path.isfile(f):
            try:
                text, _ = read_text(f)
            except (ToolError, OSError):
                continue
            return name, text[:20000]
    return None, ""
