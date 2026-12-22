"""codemap.py - a map of a code project for Code mode: every file's classes and functions with their lines (code_map), and where a name is
defined and used (find_symbol). A small model finds its way in a big project from this, instead of reading file after file.

Python is read with Python's own parser (exact, with arguments); JavaScript/TypeScript, Go, Rust, Java, C#, Kotlin, PHP, Ruby, C and C++ with
line patterns, which find definitions well enough for a map. Nothing is installed. Files are parsed again only when they change.
"""
import ast
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import threading
from contextlib import contextmanager

import agent_tools as T

LANG = {".py": "py", ".pyw": "py", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js", ".vue": "js", ".svelte": "js",
        ".go": "go", ".rs": "rs", ".java": "java", ".kt": "java", ".kts": "java", ".cs": "cs", ".php": "php", ".rb": "rb",
        ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".cxx": "c", ".hpp": "c", ".hh": "c", ".swift": "java", ".scala": "java"}
MAX_FILE = 1_500_000            # bigger files are generated or bundled: listed, not parsed
MAX_FILES = 6000
INDEX_FILE = None                                     # set by the running host; outside the projects it reads
PARSER_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}:".encode("ascii")
cache, lock = {}, threading.Lock()                     # (full path, language) -> (file signature, symbols)
inventories = {}                                      # successfully reconciled (database, root) -> file names

# (regex, kind, group of the name, nested?) per language: a line that defines something
PAT = {
    "js": [(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", "class"),
           (r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(", "function"),
           (r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)", "function"),
           (r"^\s*(?:export\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)", "type"),
           (r"^\s+(?:static\s+|async\s+|get\s+|set\s+|public\s+|private\s+|protected\s+|readonly\s+)*(?!if\b|for\b|while\b|switch\b|catch\b|return\b|function\b)([A-Za-z_$][\w$]*)\s*\([^;]*\)\s*(?::[^{=;]+)?\{\s*$", "method")],
    "go": [(r"^func\s+\([^)]*\)\s*([A-Za-z_]\w*)\s*\(", "method"), (r"^func\s+([A-Za-z_]\w*)\s*[\[(]", "function"),
           (r"^type\s+([A-Za-z_]\w*)\s+(?:struct|interface)", "type")],
    "rs": [(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:const\s+)?fn\s+([A-Za-z_]\w*)", "function"),
           (r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|union)\s+([A-Za-z_]\w*)", "type"), (r"^\s*impl(?:<[^>]*>)?\s+(?:[\w:<>]+\s+for\s+)?([A-Za-z_][\w:]*)", "impl")],
    "java": [(r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|sealed|open|data|inner|partial)\s+)*(?:class|interface|enum|record|object|struct)\s+([A-Za-z_]\w*)", "class"),
             (r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|synchronized|override|suspend|open|async|virtual)\s+)+(?:fun\s+)?[\w<>\[\],.?\s]*?\b([A-Za-z_]\w*)\s*\([^;]*$", "method"),
             (r"^\s*fun\s+(?:<[^>]*>\s*)?([A-Za-z_]\w*)\s*\(", "function"), (r"^\s*func\s+([A-Za-z_]\w*)\s*\(", "function")],
    "cs": [(r"^\s*(?:(?:public|private|protected|internal|static|sealed|abstract|partial|readonly)\s+)*(?:class|interface|enum|record|struct)\s+([A-Za-z_]\w*)", "class"),
           (r"^\s*(?:(?:public|private|protected|internal|static|override|virtual|async|abstract|sealed|extern|unsafe)\s+)+[\w<>\[\],.?\s]*?\b([A-Za-z_]\w*)\s*\([^;]*$", "method")],
    "php": [(r"^\s*(?:abstract\s+|final\s+)?(?:class|interface|trait|enum)\s+([A-Za-z_]\w*)", "class"),
            (r"^\s*(?:(?:public|private|protected|static|abstract|final)\s+)*function\s+&?([A-Za-z_]\w*)\s*\(", "function")],
    "rb": [(r"^\s*(?:class|module)\s+([A-Z][\w:]*)", "class"), (r"^\s*def\s+(?:self\.)?([A-Za-z_]\w*[?!=]?)", "function")],
    "c": [(r"^\s*(?:class|struct|union|enum)\s+([A-Za-z_]\w*)\s*(?::[^{;]*)?\{", "type"),
          (r"^(?!\s*(?:if|for|while|switch|return|else|do)\b)[A-Za-z_][\w\s\*&:<>,]*?\b([A-Za-z_~][\w:~]*)\s*\([^;]*\)\s*(?:const\s*)?(?:noexcept\s*)?\{?\s*$", "function")],
}
COMPILED = {k: [(re.compile(p), kind) for p, kind in v] for k, v in PAT.items()}


def _python(text):
    """[(line, depth, kind, name, signature)] from Python's own parser."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out = []

    def args(f):
        a = f.args
        names = [x.arg for x in a.posonlyargs + a.args] + (["*" + a.vararg.arg] if a.vararg else []) + [x.arg for x in a.kwonlyargs] + (["**" + a.kwarg.arg] if a.kwarg else [])
        return "(" + ", ".join(names) + ")"

    def walk(body, depth):
        for n in body:
            if isinstance(n, ast.ClassDef):
                bases = ", ".join(ast.unparse(b) for b in n.bases)[:80]
                out.append((n.lineno, depth, "class", n.name, f"({bases})" if bases else ""))
                walk(n.body, depth + 1)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append((n.lineno, depth, "method" if depth else "function", n.name, args(n)))
                if depth == 0:
                    walk([x for x in n.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))], depth + 1)
            elif isinstance(n, ast.Assign) and depth == 0 and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id.isupper() and len(n.targets[0].id) > 2:
                out.append((n.lineno, 0, "constant", n.targets[0].id, ""))
    walk(tree.body, 0)
    return out


def _patterns(text, lang):
    """[(line, depth, kind, name, signature)] from line patterns; depth from indentation."""
    out = []
    in_comment = False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if lang in ("js", "java", "cs", "c", "go", "rs", "php"):
            if in_comment:
                if "*/" in s:
                    in_comment = False
                continue
            if s.startswith("/*") and "*/" not in s:
                in_comment = True
                continue
            if s.startswith(("//", "*", "#")) and lang != "rb":
                continue
        if not s or len(line) > 400:
            continue
        for rx, kind in COMPILED[lang]:
            m = rx.match(line)
            if m:
                name = m.group(1)
                if name in ("if", "for", "while", "switch", "catch", "return", "new", "else", "constructor") and kind != "class":
                    break
                indent = len(line) - len(line.lstrip())
                sig = ""
                p = line.find("(", m.end(1) - 1 if m.end(1) else 0)
                if kind in ("function", "method") and p >= 0:
                    q = line.find(")", p)
                    sig = line[p:q + 1] if q > p else line[p:p + 60] + "..."
                out.append((i, 1 if indent and kind in ("method", "function") else 0, kind, name, " ".join(sig.split())[:90]))
                break
    return out


class SymbolIndex:
    """Optional cache of parsed definitions, scoped to one checkout or worktree."""
    def __init__(self, root, filename):
        self.root = os.path.normcase(os.path.realpath(root))
        self.filename = filename
        self.db, self.pending, self.removed, self.inventory = None, [], [], None

    def connect(self):
        if self.db is None and self.filename:
            try:
                self.db = sqlite3.connect(self.filename, timeout=.05)
                self.db.execute("CREATE TABLE IF NOT EXISTS symbols (root TEXT, path TEXT, digest TEXT, definitions TEXT, PRIMARY KEY(root, path))")
            except (OSError, sqlite3.Error):
                self.close()
                self.filename = None
        return self.db is not None

    def reconcile(self, names):
        """Remove deleted or renamed entries after a complete scan of this root."""
        if not self.filename:
            return
        with lock:
            if inventories.get((self.filename, self.root)) == names:
                return
        if not self.connect():
            return
        try:
            rows = self.db.execute("SELECT path FROM symbols WHERE root=?", (self.root,))
            self.removed = [(self.root, path) for (path,) in rows if path not in names]
            self.inventory = names
        except sqlite3.Error:
            pass

    def lookup(self, path, digest):
        if not self.connect():
            return None
        try:
            row = self.db.execute("SELECT definitions FROM symbols WHERE root=? AND path=? AND digest=?",
                                  (self.root, path, digest)).fetchone()
            if row is None:
                return None
            items = json.loads(row[0])
            if isinstance(items, list) and all(isinstance(s, list) and len(s) == 5 and isinstance(s[0], int)
                                              and isinstance(s[1], int) and all(isinstance(v, str) for v in s[2:])
                                              and (s[2] != "lines" or re.fullmatch(r"[0-9]{1,8}", s[3])) for s in items):
                return items
        except (ValueError, sqlite3.Error):
            pass
        return None

    def save(self, path, digest, definitions):
        if self.db is not None:
            self.pending.append((self.root, path, digest, json.dumps(definitions)))

    def close(self):
        if self.db is None:
            return
        try:
            if self.pending or self.removed:
                with self.db:
                    if self.removed:
                        self.db.executemany("DELETE FROM symbols WHERE root=? AND path=?", self.removed)
                    if self.pending:
                        self.db.executemany("INSERT OR REPLACE INTO symbols VALUES (?, ?, ?, ?)", self.pending)
            if self.inventory is not None:
                with lock:
                    inventories[(self.filename, self.root)] = self.inventory
                    if len(inventories) > 32:
                        inventories.pop(next(iter(inventories)))
        except sqlite3.Error:
            pass
        finally:
            self.db.close()
            self.db = None


def file_signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def symbols(full, index=None, path=None, st=None):
    """The definitions in one file, from the cache while it is unchanged. -> [(line, depth, kind, name, sig)] or None (not code)."""
    lang = LANG.get(os.path.splitext(path or full)[1].lower())
    if not lang:
        return None
    try:
        st = st or os.stat(full)
    except OSError:
        return None
    signature = file_signature(st)
    key = full, lang
    with lock:
        c = cache.get(key)
        if c and c[0] == signature:
            return c[1]
    if st.st_size > MAX_FILE:
        syms = []
    else:
        try:
            text, _ = T.read_text(full)
        except (T.ToolError, OSError):
            return None
        syms = None
        if index is not None and index.filename:
            digest = hashlib.sha256(PARSER_VERSION + text.encode("utf-8")).hexdigest()
            syms = index.lookup(path, digest)
        if syms is None:
            syms = (_python(text) or []) if lang == "py" else _patterns(text, lang)
            syms.append((0, -1, "lines", str(text.count("\n") + 1), ""))
            if index is not None and index.db is not None:
                index.save(path, digest, syms)
    with lock:
        cache[key] = (signature, syms)
    return syms


def files(root, path=".", onerror=None):
    base = T.resolve(root, path)
    if os.path.isfile(base):
        return [base]
    out = []
    for d, dirs, names in os.walk(base, onerror=onerror):
        try:
            T.resolve(root, d)
        except T.ToolError:
            dirs.clear()
            continue
        dirs[:] = sorted(x for x in dirs if x not in T.SKIP_DIRS and not x.startswith(".") and x not in ("dist", "build", "out", "vendor", "third_party", "pylib", "__pycache__", "venv", ".venv", "env"))
        for n in sorted(names):
            if os.path.splitext(n)[1].lower() in LANG and not n.endswith((".min.js", ".bundle.js", ".d.ts")):
                out.append(os.path.join(d, n))
                if len(out) >= MAX_FILES:
                    return out
    return out


@contextmanager
def indexed_files(root, path="."):
    """Discover live paths, recheck project boundaries, and cache only parsed definitions."""
    root = os.path.realpath(root)
    index = SymbolIndex(root, INDEX_FILE)

    def scan():
        errors = []
        found = files(root, path, onerror=errors.append)
        if index.filename and not errors and len(found) < MAX_FILES and T.resolve(root, path) == root:
            index.reconcile({os.path.relpath(full, root).replace("\\", "/") for full in found})
        for full in found:
            try:
                st = os.lstat(full)
                if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    safe = T.resolve(root, full)
                    st = os.stat(safe)
                else:
                    safe = full
            except (OSError, T.ToolError):
                continue
            if stat.S_ISREG(st.st_mode):
                name = os.path.relpath(full, root).replace("\\", "/")
                yield name, symbols(safe, index, name, st) or []

    try:
        yield scan()
    finally:
        index.close()


def code_map(root, path=".", room=24000):
    """The map: per code file its classes, functions and methods with their line numbers. Too big for the room: methods are left out
    first, then the smallest files' contents; it says how to see the rest."""
    per = []
    with indexed_files(root, path) as fs:
        for name, syms in fs:
            lines = next((int(s[3]) for s in syms if s[2] == "lines"), 0)
            per.append((name, lines, [s for s in syms if s[2] != "lines"]))
    if not per:
        return "(no code files here)"

    one = len(per) == 1                                  # constants only when a single file is asked for

    def render(detail):
        out = []
        if detail == 0:                                  # one line a file: its main names
            for name, lines, syms in per:
                top = [s[3] + ("()" if s[2] in ("function",) else "") for s in syms if s[1] == 0 and s[2] != "constant"]
                more = f" +{len(top) - 12} more" if len(top) > 12 else ""
                out.append(f"{name} ({lines:,} lines): {', '.join(top[:12])}{more}" if top else f"{name} ({lines:,} lines)")
            return "\n".join(out)
        for name, lines, syms in per:
            shown = [s for s in syms if (one or s[2] != "constant") and (detail == 2 or (detail == 1 and s[1] == 0))]
            out.append(f"{name}  ({lines:,} lines)" + ("" if shown or not syms else f"  [{len(syms)} definitions; code_map with this path shows them]"))
            for ln, depth, kind, nm, sig in shown:
                k = {"class": "class ", "type": "type ", "impl": "impl ", "constant": ""}.get(kind, "")
                out.append(f"{'    ' * (depth + 1)}{k}{nm}{sig}  L{ln}")
        return "\n".join(out)
    text = render(2)
    note = ""
    if len(text) > room:
        text, note = render(1), "\n[methods left out to fit; code_map with a folder or file as path shows everything there]"
    if len(text) > room:
        text, note = render(0), "\n[one line a file to fit the whole project; code_map with a folder or file as path shows its classes, functions and lines]"
    if len(text) > room:
        text = text[:room].rsplit("\n", 1)[0]
        note = "\n[cut to fit; code_map with a folder or file as path shows the rest]"
    total = sum(len(s) for _, _, s in per)
    return f"{len(per)} code files, {total:,} definitions ({path}):\n" + text + note


def find_symbol(root, name, room=16000):
    """Definitions and uses, with exact qualified matches first when the map can identify them."""
    name = str(name or "").strip()
    if not re.fullmatch(r"[A-Za-z_$~][\w$:.~]*", name):
        raise T.ToolError("give a single name, such as a function, class or method name")
    parts = re.split(r"[.:]+", name)
    short = parts[-1]
    if not short:
        raise T.ToolError("a qualified name must end with its symbol, such as Cart.total")
    defs, where = [], set()
    with indexed_files(root) as fs:
        for path, syms in fs:
            module = os.path.splitext(path)[0].split("/")
            if module[-1] == "__init__":
                module.pop()
            owners = []
            for ln, depth, kind, nm, sig in syms:
                if kind == "lines":
                    continue
                while owners and owners[-1][0] >= depth:
                    owners.pop()
                if nm == short:
                    qualified = [*module, *(owner for _, owner in owners), nm]
                    location = f"{path}:{ln}"
                    defs.append((qualified[-len(parts):] == parts, f"{location}  {kind} {nm}{sig}"))
                    where.add(location)
                if kind in ("class", "impl"):
                    owners.append((depth, nm))
    defs.sort(key=lambda d: not d[0])
    hits = T.search(root, rf"\b{re.escape(short)}\b", ".", None, max_hits=400)
    uses = [h for h in hits.splitlines() if h and not h.startswith("[") and ":".join(h.split(":", 2)[:2]) not in where] if hits != "(no matches)" else []
    if len(parts) > 1:
        exact_use = re.compile(r"(?<![\w$])" + r"\s*(?:\.|::)\s*".join(map(re.escape, parts)) + r"(?![\w$])")
        uses.sort(key=lambda u: not exact_use.search(u.split(":", 2)[-1]))
    calls = [u for u in uses if re.search(rf"\b{re.escape(short)}\s*\(", u.split(":", 2)[-1])]
    files_using = sorted({u.split(":", 1)[0] for u in uses})
    out = [f"DEFINED ({len(defs)}):"] + ([d for _, d in defs] or ["  (no definition found in the project's code files: it may come from a library)"])
    out += [f"\nUSED in {len(files_using)} file(s), {len(uses)} line(s){f', {len(calls)} of them calls' if calls else ''}:"] + uses
    text = "\n".join(out)
    if len(text) > room:
        text = text[:room].rsplit("\n", 1)[0] + "\n[cut to fit: search_files with a path narrows it]"
    return text + ("\n[stopped at 400 matching lines]" if len(hits.splitlines()) >= 400 else "")
