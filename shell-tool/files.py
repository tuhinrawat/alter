"""files.py - finding, sorting, renaming, moving and recycling the person's files (tools find_files and change_files).

The model only says what it wants; the exact list of changes is worked out here and shown on one card before anything happens.
Never      overwrites (a taken name becomes "name (2)"), deletes for good (the Recycle Bin instead), or touches Windows, programs, app data,
           hidden or system files, Alter itself, or a file that changed after the card was shown.
Undo       every change is written to <Alter>\\file-undo; change_files with undo puts it back, also out of the Recycle Bin.
Names of files are private: a chat that has seen them is treated like one that has read an account.
"""
import ctypes
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from ctypes import wintypes as wt

import outbound
import workfolder

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
JOURNAL = os.path.join(ROOT, "file-undo")                            # not in the repository (allow-list)
HOME = os.path.realpath(os.path.expanduser("~"))
KNOWN = {"desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "downloads": "374DE290-123F-4565-9164-39C4925E467B",
         "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB", "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "music": "4BD8D571-6D19-48D3-BE97-422220080E43"}
KINDS = {"Pictures": "jpg jpeg png gif bmp webp heic heif tif tiff svg ico raw cr2 nef", "Videos": "mp4 mkv mov avi wmv webm m4v mpg mpeg", "Music": "mp3 wav flac m4a aac ogg wma opus",
         "Documents": "pdf doc docx odt rtf txt md epub pages", "Spreadsheets": "xls xlsx xlsm csv tsv ods numbers", "Presentations": "ppt pptx odp key", "Archives": "zip rar 7z tar gz bz2 xz iso",
         "Programs": "exe msi msix appx apk dmg jar", "Code": "py js ts tsx jsx html css json xml yml yaml sql sh ps1 ipynb java c cpp h cs go rs php rb"}
KIND_OF = {e: k for k, v in KINDS.items() for e in v.split()}
UNFINISHED = {"crdownload", "part", "partial", "tmp", "download", "opdownload"}
MAX_OPS, MAX_FOUND, KEEP = 2000, 100, 60
H = None


def init(host):
    global H
    H = host


class FileError(Exception):
    pass


# ------------------------------------------------------------------ places
def known(name):
    """Where Windows keeps Downloads and the like; OneDrive may have moved them."""
    g = uuid.UUID(KNOWN[name]).bytes_le
    p = ctypes.c_wchar_p()
    f = ctypes.WinDLL("shell32").SHGetKnownFolderPath
    f.argtypes = [ctypes.c_char_p, wt.DWORD, wt.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    if f(g, 0, None, ctypes.byref(p)):
        return os.path.join(HOME, name.capitalize())
    try:
        return p.value
    finally:
        ctypes.WinDLL("ole32").CoTaskMemFree(p)


def within(p, top):
    p, top = os.path.normcase(p), os.path.normcase(top).rstrip("\\")
    return p == top or p.startswith(top + "\\")


def off_limits(p):
    """Why Alter keeps out of this place, or None. p is a real, absolute path."""
    env = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData")]
    if any(e and within(p, e) for e in env) or within(p, os.path.join(HOME, "AppData")):
        return "that belongs to Windows or to a program"
    if within(p, ROOT) or within(p, HERE):
        return "that is Alter itself"
    parts = p.split("\\")
    if p.startswith("\\\\"):
        return "network places are not supported"
    if any(x.startswith(".") and len(x) > 1 for x in parts) or any(x.lower() in ("$recycle.bin", "system volume information", "node_modules") for x in parts):
        return "that is a hidden or program folder"
    if within(p, os.environ.get("SystemDrive", "C:") + "\\") and not within(p, HOME) and not workfolder.inside(p):
        return "on the Windows drive only your own folders can be used"
    return None


def place(text, must=True):
    """A folder or file the model named -> its real path, if Alter may work there."""
    t = workfolder.resolve(text)                                    # a relative path is inside the working folder
    first, _, rest = t.replace("/", "\\").partition("\\")
    if first.lower() in KNOWN:
        t = os.path.join(known(first.lower()), rest) if rest else known(first.lower())
    elif first == "~":
        t = os.path.join(HOME, rest)
    if not re.match(r"[A-Za-z]:\\", t.replace("/", "\\")):
        raise FileError(f"{text!r} is not a full path; give one such as C:\\Users\\...\\file.pdf, or start with Downloads, Desktop, Documents, Pictures, Videos or Music"
                        + ("" if workfolder.get() else ", or pick a working folder next to the message box"))
    if ":" in t[2:]:
        raise FileError("that is not a file name")
    p = os.path.realpath(t)
    if why := off_limits(p):
        raise FileError(f"{p}: {why}")
    if must and not os.path.lexists(p):
        raise FileError(f"{p} does not exist")
    return p


def hidden(st):
    return bool(st.st_file_attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))


def ext(name):
    return os.path.splitext(name)[1].lstrip(".").lower()


def short(p):
    for n in KNOWN:
        k = known(n)
        if within(p, k):
            return os.path.join(n.capitalize(), os.path.relpath(p, k)) if os.path.normcase(p) != os.path.normcase(k) else n.capitalize()
    return p


def size(n):
    for u in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u in ("bytes", "KB") else f"{n:.1f} {u}"
        n /= 1024


# ------------------------------------------------------------------ finding
def find(args):
    """Names, sizes and dates only; contents are never read."""
    tops = [place(args["folder"])] if args.get("folder") else [workfolder.get()] if workfolder.get() and not args.get("everywhere") else [p for p in dict.fromkeys(os.path.realpath(known(n)) for n in KNOWN) if os.path.isdir(p) and not off_limits(p)]
    q = str(args.get("name") or "").casefold().strip()
    wild, words = any(c in q for c in "*?"), q.split()
    kind = str(args.get("kind") or "").strip().lower()
    kinds = {e for k, v in KINDS.items() if k.lower() == kind for e in v.split()} or ({kind.lstrip(".")} if kind else set())
    now, days, old, big = time.time(), args.get("changed_within_days"), args.get("older_than_days"), args.get("larger_than_mb")
    hits, seen, end, stack, cut, done = [], 0, time.monotonic() + 25, list(tops), False, set()
    while stack:
        top = stack.pop()
        if os.path.normcase(top) in done:
            continue
        done.add(os.path.normcase(top))
        try:
            entries = list(os.scandir(top))
        except OSError:
            continue
        for e in entries:
            seen += 1
            try:
                st = e.stat(follow_symlinks=False)
                if hidden(st) or e.is_symlink() or getattr(st, "st_reparse_tag", 0) == 0xA0000003:
                    continue
                if e.is_dir(follow_symlinks=False):
                    if not off_limits(e.path):
                        stack.append(e.path)
                    if not (kind == "folder" and q):
                        continue
                elif kind == "folder":
                    continue
            except OSError:
                continue
            n = e.name.casefold()
            if (q and not (fnmatch.fnmatch(n, q) if wild else all(w in n for w in words))) or (kinds and kind != "folder" and ext(e.name) not in kinds):
                continue
            if (days and now - st.st_mtime > days * 86400) or (old and now - st.st_mtime < old * 86400) or (big and st.st_size < big * 1048576):
                continue
            hits.append((e.path, st.st_size, st.st_mtime))
        if time.monotonic() > end:
            cut = True
            break
    hits.sort(key=lambda h: -h[1] if args.get("sort") == "size" else -h[2])
    out = [f"{len(hits)} found, {size(sum(h[1] for h in hits))} in all" + (f"; the first {MAX_FOUND}" if len(hits) > MAX_FOUND else "") + f" (looked at {seen} entries in {', '.join(short(t) for t in tops)}" + ("; stopped after 25 s, so there may be more" if cut else "") + ")"]
    out += [f"{p} | {size(s)} | {dt.datetime.fromtimestamp(m):%d %b %Y %H:%M}" for p, s, m in hits[:MAX_FOUND]]
    return "\n".join(out)


# ------------------------------------------------------------------ working out the changes
def free(path, taken):
    """The path itself, or the same with (2), (3)... when that name is used on disk or by this plan."""
    base, e = os.path.splitext(path)
    n, p = 1, path
    while os.path.normcase(p) in taken or os.path.lexists(p):
        n += 1
        p = f"{base} ({n}){e}"
    taken.add(os.path.normcase(p))
    return p


def good_name(name):
    name = str(name or "").strip()
    if not name or len(name) > 200 or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name[-1] in ". " or re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I):
        raise FileError(f"{name!r} cannot be a file name")
    return name


def report(text):
    """One of the reports Alter made, which may be copied out of its folder. -> (path, what it was like) or None"""
    p = os.path.realpath(str(text or "").strip().strip('"'))
    if getattr(H, "reports", None) and within(p, H.reports.DIR) and os.path.isfile(p):
        st = os.lstat(p)
        return p, [st.st_size, st.st_mtime_ns]
    return None


def source(text):
    p = place(text)
    st = os.lstat(p)
    if hidden(st):
        raise FileError(f"{p} is a hidden or system file")
    if os.path.dirname(p) == p or os.path.normcase(p) in {os.path.normcase(os.path.realpath(x)) for x in (HOME, *(known(n) for n in KNOWN))}:
        raise FileError(f"{p} is one of the main folders and stays where it is")
    return p, [st.st_size, st.st_mtime_ns]


def plan(args):
    """-> [{op: move | folder | recycle, from, to, was}], what was left alone. Nothing is changed."""
    ops, taken, left, used = [], set(), [], set()
    if args.get("sort_folder"):
        top, by = place(args["sort_folder"]), args.get("sort_by") or "type"
        if by not in ("type", "month", "year"):
            raise FileError("sort_by is type, month or year")
        if not os.path.isdir(top):
            raise FileError(f"{top} is not a folder")
        rows = sorted((e for e in os.scandir(top)), key=lambda e: e.name.casefold())
        for e in rows:
            st = e.stat(follow_symlinks=False)
            if e.is_dir(follow_symlinks=False):
                continue                                              # folders, and what is in them, stay
            x = ext(e.name)
            if hidden(st) or e.is_symlink() or x in ("lnk", "url", "ini") or x in UNFINISHED:
                left.append(e.name)
                continue
            at = dt.datetime.fromtimestamp(st.st_mtime)
            to = os.path.join(top, KIND_OF.get(x, "Other") if by == "type" else f"{at:%Y-%m}" if by == "month" else f"{at:%Y}", e.name)
            ops.append({"op": "move", "from": e.path, "to": free(to, taken), "was": [st.st_size, e.stat().st_mtime_ns]})
    for c in args.get("changes") or []:
        if not isinstance(c, dict):
            raise FileError("each change is an object with do and path")
        do = c.get("do")
        if do == "new_folder":
            p = place(c.get("path"), must=False)
            good_name(os.path.basename(p))
            if os.path.lexists(p):
                continue
            ops.append({"op": "folder", "to": p})
            continue
        own = report(c.get("path")) if do in ("copy", "move") else None
        if own:                                                       # a report Alter made: it goes out as a copy, the original stays
            do, (p, was) = "copy", own
        else:
            p, was = source(c.get("path"))
        if os.path.normcase(p) in used:
            raise FileError(f"{p} is in the list twice")
        used.add(os.path.normcase(p))
        if do == "recycle":
            ops.append({"op": "recycle", "from": p, "was": was})
        elif do == "rename":
            to = os.path.join(os.path.dirname(p), good_name(c.get("to")))
            if to != p:
                same = os.path.normcase(to) == os.path.normcase(p)                # only upper and lower case change
                ops.append({"op": "move", "from": p, "to": to if same else free(to, taken), "was": was})
        elif do == "copy":
            folder = place(c.get("to"), must=False)
            if os.path.isdir(p) or (os.path.lexists(folder) and not os.path.isdir(folder)):
                raise FileError("copy takes a file, and to is a folder")
            ops.append({"op": "copy", "from": p, "to": free(os.path.join(folder, os.path.basename(p)), taken), "was": was})
        elif do == "move":
            folder = place(c.get("to"), must=False)
            if os.path.lexists(folder) and not os.path.isdir(folder):
                raise FileError(f"{folder} is a file, not a folder")
            if os.path.isdir(p) and within(folder, p):
                raise FileError(f"{p} cannot be moved into itself")
            if os.path.normcase(folder) != os.path.normcase(os.path.dirname(p)):
                ops.append({"op": "move", "from": p, "to": free(os.path.join(folder, os.path.basename(p)), taken), "was": was})
        else:
            raise FileError("do is move, copy, rename, new_folder or recycle")
    if len(ops) > MAX_OPS:
        raise FileError(f"that would be {len(ops)} changes; at most {MAX_OPS} at a time")
    return ops, left


def card(ops):
    """One row for each kind of change and target folder, with every name under it."""
    rows, groups = [], {}
    for o in ops:
        if o["op"] == "folder":
            groups.setdefault(("New folder", ""), []).append(short(o["to"]))
        elif o["op"] == "recycle":
            groups.setdefault(("To the Recycle Bin", ""), []).append(short(o["from"]) + ("\\ (a folder, with everything in it)" if os.path.isdir(o["from"]) else ""))
        elif o["op"] == "copy":
            groups.setdefault(("Save a copy in", short(os.path.dirname(o["to"]))), []).append(os.path.basename(o["to"]))
        elif os.path.dirname(o["from"]) == os.path.dirname(o["to"]):
            groups.setdefault(("Rename in", short(os.path.dirname(o["to"]))), []).append(f"{os.path.basename(o['from'])}  →  {os.path.basename(o['to'])}")
        else:
            a, b = os.path.basename(o["from"]), os.path.basename(o["to"])
            groups.setdefault(("Move to", short(os.path.dirname(o["to"]))), []).append(short(o["from"]) + (f"  →  {b}" if a != b else ""))
    for (what, where), names in groups.items():
        odd = any(ext(n.split("  →  ")[0]) != ext(n.split("  →  ")[1]) for n in names) if what == "Rename in" else False
        rows.append({"what": f"{what}{' ' + where if where else ''}: {len(names)}", "text": "\n".join(names), "warn": "this changes the file type ending" if odd else ""})
    return rows


# ------------------------------------------------------------------ doing it
def volume(p):
    return os.path.splitdrive(os.path.abspath(p))[0].upper()


def sha(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class FILEOP(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort), ("aborted", wt.BOOL), ("maps", ctypes.c_void_p), ("title", wt.LPCWSTR)]


def recycle(p):
    """To the Recycle Bin. If Windows would delete it for good instead, it asks the person itself (FOF_WANTNUKEWARNING)."""
    if ctypes.windll.kernel32.GetDriveTypeW(volume(p) + "\\") != 3:
        raise OSError("that drive has no Recycle Bin")
    buf = ctypes.create_unicode_buffer(p + "\0")
    op = FILEOP(None, 3, ctypes.cast(buf, ctypes.c_void_p), None, 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000, False, None, None)
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if r or op.aborted or os.path.lexists(p):
        raise OSError("Windows did not put it in the Recycle Bin")


def make_dirs(d, made):
    need = []
    while not os.path.isdir(d):
        need.append(d)
        d = os.path.dirname(d)
    for x in reversed(need):
        os.mkdir(x)
        made.append(x)


def copy(a, b):
    """A new file with the same content; a name that is taken is never overwritten. -> what it is like, for the undo"""
    part = b + ".alter-part"
    try:
        with open(a, "rb") as f, open(part, "xb") as g:
            shutil.copyfileobj(f, g, 4 << 20)
        if sha(a) != sha(part):
            raise OSError("the copy was not identical")
        os.rename(part, b)
    except OSError:
        if os.path.exists(part):
            os.remove(part)
        raise
    st = os.lstat(b)
    return [st.st_size, st.st_mtime_ns]


def move(a, b):
    if volume(a) == volume(b):
        os.rename(a, b)                                               # on Windows this fails when b exists: nothing is ever overwritten
        return
    if os.path.isdir(a):
        raise OSError("a whole folder cannot be moved to another drive yet")
    part = b + ".alter-part"
    with open(a, "rb") as f, open(part, "xb") as g:
        shutil.copyfileobj(f, g, 4 << 20)
    try:
        if sha(a) != sha(part):
            raise OSError("the copy was not identical")
        shutil.copystat(a, part)
        os.rename(part, b)
    except OSError:
        os.remove(part)
        raise
    recycle(a)


def carry_out(ops, stop=lambda: False):
    """-> (what was done, folders made, [what went wrong])"""
    done, made, bad = [], [], []
    for o in ops:
        if stop():
            bad.append("stopped before the rest")
            break
        try:
            if o["op"] == "folder":
                make_dirs(o["to"], made)
                continue
            st = os.lstat(o["from"])
            if [st.st_size, st.st_mtime_ns] != o["was"]:
                raise OSError("it changed after you were asked")
            if o["op"] == "recycle":
                recycle(o["from"])
            elif o["op"] == "copy":
                make_dirs(os.path.dirname(o["to"]), made)
                o["is"] = copy(o["from"], o["to"])
            else:
                make_dirs(os.path.dirname(o["to"]), made)
                move(o["from"], o["to"])
            done.append({k: o[k] for k in ("op", "from", "to", "is") if k in o})
        except OSError as e:
            bad.append(f"{os.path.basename(o.get('from') or o['to'])}: " + ("it is open in a program" if getattr(e, "winerror", 0) == 32 else e.strerror or str(e)))
    return done, made, bad


def journals():
    try:
        return sorted((x[:-5] for x in os.listdir(JOURNAL) if re.fullmatch(r"[0-9a-f-]+\.json", x)), reverse=True)
    except OSError:
        return []


def write(i, d):
    os.makedirs(JOURNAL, exist_ok=True)
    tmp = os.path.join(JOURNAL, i + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(JOURNAL, i + ".json"))
    for old in journals()[KEEP:]:
        os.remove(os.path.join(JOURNAL, old + ".json"))


def back_from_bin(paths):
    """-> the paths that Windows put back where they were"""
    if not paths:
        return []
    with tempfile.TemporaryDirectory() as t:
        src, out = os.path.join(t, "in.json"), os.path.join(t, "out.json")
        with open(src, "w", encoding="utf-8") as f:
            json.dump(paths, f)
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-STA", "-File", os.path.join(HERE, "bin_restore.ps1"), "-In", src, "-Out", out], capture_output=True, timeout=180, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with open(out, encoding="utf-8-sig") as f:
                return [p for p in json.load(f) if os.path.lexists(p)]
        except (OSError, ValueError):
            return []


def undo(i, ask):
    ids = [x for x in journals() if not read(x).get("undone")]
    if i and i not in ids:
        raise FileError("there is no such change to undo, or it was undone already")
    if not ids:
        raise FileError("there is nothing to undo")
    i = i or ids[0]
    d = read(i)
    moves = [o for o in reversed(d["done"]) if o["op"] == "move" and os.path.lexists(o["to"]) and (not os.path.lexists(o["from"]) or os.path.normcase(o["from"]) == os.path.normcase(o["to"]))]
    bins = [o["from"] for o in d["done"] if o["op"] == "recycle" and not os.path.lexists(o["from"])]
    rows = card([{"op": "move", "from": o["to"], "to": o["from"]} for o in moves])
    copies = [o["to"] for o in d["done"] if o["op"] == "copy" and os.path.isfile(o["to"]) and [os.lstat(o["to"]).st_size, os.lstat(o["to"]).st_mtime_ns] == o.get("is")]      # not one that was worked on since
    if copies:
        rows.append({"what": f"The copies, to the Recycle Bin: {len(copies)}", "text": "\n".join(short(p) for p in copies), "warn": ""})
    if bins:
        rows.append({"what": f"Out of the Recycle Bin, back to where they were: {len(bins)}", "text": "\n".join(short(p) for p in bins), "warn": ""})
    empty = []
    for x in reversed(d["made"]) if not rows else ():                 # only folders were made: the ones that are still empty go again
        if os.path.isdir(x) and all(os.path.join(x, n) in empty for n in os.listdir(x)):
            empty.append(x)
    if empty:
        rows.append({"what": f"Remove the empty folders that were made: {len(empty)}", "text": "\n".join(short(p) for p in empty), "warn": ""})
    if not rows:
        raise FileError("those files are no longer where Alter put them, so there is nothing to undo")
    if not ask(rows, f"undoes the change of {d['at'][:16].replace('T', ' ')}"):
        return "error: the person declined. Nothing was changed.", True
    n, bad = 0, []
    for o in moves:
        try:
            os.makedirs(os.path.dirname(o["from"]), exist_ok=True)
            move(o["to"], o["from"])
            n += 1
        except OSError as e:
            bad.append(f"{os.path.basename(o['to'])}: {e.strerror or e}")
    for p in copies:
        try:
            recycle(p)
            n += 1
        except OSError as e:
            bad.append(f"{os.path.basename(p)}: {e.strerror or e}")
    got = back_from_bin(bins)
    bad += [f"{os.path.basename(p)}: not found in the Recycle Bin" for p in bins if p not in got]
    for x in reversed(d["made"]):
        try:
            os.rmdir(x)                                               # only if it is empty
        except OSError:
            pass
    write(i, {**d, "undone": True})
    if empty:
        left = [x for x in empty if os.path.isdir(x)]
        return f"Removed {len(empty) - len(left)} of {len(empty)} empty folders." + (" STILL THERE: " + "; ".join(short(x) for x in left) if left else ""), bool(left)
    return f"Put back {n + len(got)} of {len(d['done'])}." + (" NOT PUT BACK: " + "; ".join(bad[:15]) if bad else ""), bool(bad)


def read(i):
    with open(os.path.join(JOURNAL, i + ".json"), encoding="utf-8") as f:
        return json.load(f)


def tool(name, args, by, call_id=None):
    """find_files and change_files. -> (text for the model, failed, private)"""
    def ask(rows, why, grant=None):
        flat = "\n".join(r["what"] + "\n" + "\n".join("   | " + t for t in r["text"].splitlines()) for r in rows)
        return H.ask(flat, why, False, call_id, extra={"kind": "desktop", "cwd": "Files", "goal": str(args.get("why") or "")[:300], "steps": rows, "app": "Files", "by": by, "grant": grant}, key=uuid.uuid4().hex)[0] == "allow"
    try:
        if name == "find_files":
            text = find(args)
            outbound.remember(text)
            return "PRIVATE (names of the person's files; keep them out of web searches).\n" + text, False, True
        if args.get("undo"):
            text, bad = undo(None if args["undo"] is True or args["undo"] == "last" else str(args["undo"]), ask)
            return ("" if text.startswith("error") else "PRIVATE. ") + text, bad, True
        ops, left = plan(args)
        if not ops:
            return "Nothing to change: everything is already as asked." + (f" Left alone: {', '.join(left[:20])}" if left else ""), False, False
        top = workfolder.get()
        out = [o for o in ops if top and not all(workfolder.inside(x, top) for x in (o.get("from"), o.get("to")) if x)]
        warn = [{"what": f"Outside your working folder ({len(out)} of {len(ops)})", "text": top}] if out else []
        if not ask(warn + card(ops), f"{len(ops)} changes. Nothing is overwritten, and it can be undone", ("copies", ops)):
            return "error: the person declined. Nothing was changed. Do not try it another way.", True, False
        i = time.strftime("%Y%m%d-%H%M%S-") + f"{time.time_ns() // 1000000 % 1000:03d}" + uuid.uuid4().hex[:4]      # two changes in one second keep their order
        write(i, {"at": dt.datetime.now().isoformat(), "done": ops, "made": [], "unfinished": True})      # if the PC stops now, undo still knows what was meant
        done, made, bad = carry_out(ops)
        write(i, {"at": dt.datetime.now().isoformat(), "done": done, "made": made})
        outbound.remember("\n".join(os.path.basename(o.get("to") or o["from"]) for o in done))
        lines = [r["what"] for r in card([o for o in done if o["op"] != "recycle"])] + ([f"To the Recycle Bin: {n}"] if (n := sum(o["op"] == "recycle" for o in done)) else []) + ([f"New folders: {len(made)}"] if made else [])
        return (f"PRIVATE. DONE: {len(done) + sum(o['op'] == 'folder' for o in ops)} of {len(ops)} changes.\n" + "\n".join(lines) + ("\nNOT DONE: " + "; ".join(bad[:20]) if bad else "")
                + (f"\nLeft alone (shortcuts, hidden or unfinished files): {len(left)}" if left else "") + f"\nIt can be undone with change_files, undo: \"{i}\"."), bool(bad), True
    except FileError as e:
        return f"error: {e}. Nothing was changed.", True, False
