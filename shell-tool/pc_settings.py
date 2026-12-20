"""pc_settings.py - everyday Windows settings (tool pc_settings): read them, change one after a yes, or open the right Settings page.

Two fixed lists: what Alter can change itself, and the pages it can only open. Security, sign-in, accounts, updates, privacy, network and
drivers are on neither. Each change is read back, and the old value is told, so that it can be put back.
"""
import ctypes
import json
import os
import re
import subprocess
import uuid
import winreg
from ctypes import wintypes as wt

HERE = os.path.dirname(os.path.abspath(__file__))
THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
NOWIN = subprocess.CREATE_NO_WINDOW
PAGES = {"display": "display", "night light": "nightlight", "sound": "sound", "bluetooth and devices": "bluetooth", "printers": "printers", "mouse": "mousetouchpad", "keyboard": "typing", "touchpad": "devices-touchpad", "notifications": "notifications",
         "focus": "quiethours", "power and battery": "powersleep", "storage": "storagesense", "multitasking": "multitasking", "background": "personalization-background", "colors": "colors", "themes": "themes", "lock screen": "lockscreen",
         "taskbar": "taskbar", "start menu": "personalization-start", "fonts": "fonts", "default apps": "defaultapps", "installed apps": "appsfeatures", "startup apps": "startupapps", "date and time": "dateandtime", "language and region": "regionlanguage",
         "text size": "easeofaccess-display", "magnifier": "easeofaccess-magnifier", "about this pc": "about"}
H = None


def init(host):
    global H
    H = host


class SettingError(Exception):
    pass


# ------------------------------------------------------------------ how each is read and set
def reg(path, name, default):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def reg_set(path, names, value):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
        for n in names:
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, value)


def tell(what):
    """Tells the open windows that something changed, as Settings does."""
    ctypes.windll.user32.SendMessageTimeoutW(wt.HWND(0xFFFF), 0x1A, 0, ctypes.c_wchar_p(what), 2, 2000, None)


def refresh_folders():
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    tell("ShellState")


def spi_get(code):
    v = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(code, 0, ctypes.byref(v), 0)
    return v.value


def audio(*args):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HERE, "audio.ps1"), *map(str, args)], capture_output=True, text=True, timeout=40, creationflags=NOWIN)
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise SettingError("Windows gave no answer about the sound; is there a speaker or headset?")


def power(sub, what, minutes=None):
    """Minutes on mains power, 0 for never."""
    exe = os.path.join(os.environ["SystemRoot"], "System32", "powercfg.exe")
    if minutes is not None:
        r = subprocess.run([exe, "/setacvalueindex", "SCHEME_CURRENT", sub, what, str(minutes * 60)], capture_output=True, timeout=20, creationflags=NOWIN)
        if r.returncode or subprocess.run([exe, "/setactive", "SCHEME_CURRENT"], capture_output=True, timeout=20, creationflags=NOWIN).returncode:
            raise SettingError("Windows did not accept that")
    out = subprocess.run([exe, "/query", "SCHEME_CURRENT", sub, what], capture_output=True, text=True, timeout=20, creationflags=NOWIN).stdout
    nums = re.findall(r"0x([0-9a-f]{8})\s*$", out, re.M | re.I)          # the last two: mains, battery (in every language)
    if len(nums) < 2:
        raise SettingError("Windows did not say")
    return int(nums[-2], 16) // 60


def wallpaper(path=None):
    if path is not None:
        p = os.path.realpath(str(path))
        if not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in (".jpg", ".jpeg", ".png", ".bmp"):
            raise SettingError("give the full path of a JPG, PNG or BMP picture on this PC")
        if not ctypes.windll.user32.SystemParametersInfoW(0x14, 0, ctypes.c_wchar_p(p), 3):
            raise SettingError("Windows did not accept that picture")
    b = ctypes.create_unicode_buffer(600)
    ctypes.windll.user32.SystemParametersInfoW(0x73, 600, b, 0)
    return b.value


def theme_set(on):
    reg_set(THEME, ("AppsUseLightTheme", "SystemUsesLightTheme"), 0 if on else 1)
    tell("ImmersiveColorSet")


def explorer_set(name, value):
    reg_set(EXPLORER, (name,), value)
    refresh_folders()


YES = {"kind": "on or off"}
SETTINGS = {
    "dark mode": {**YES, "get": lambda: reg(THEME, "AppsUseLightTheme", 1) == 0, "set": theme_set},
    "transparency": {**YES, "get": lambda: reg(THEME, "EnableTransparency", 1) == 1, "set": lambda v: (reg_set(THEME, ("EnableTransparency",), int(v)), tell("ImmersiveColorSet"))},
    "show file extensions": {**YES, "get": lambda: reg(EXPLORER, "HideFileExt", 1) == 0, "set": lambda v: explorer_set("HideFileExt", int(not v))},
    "show hidden files": {**YES, "get": lambda: reg(EXPLORER, "Hidden", 2) == 1, "set": lambda v: explorer_set("Hidden", 1 if v else 2)},
    "taskbar alignment": {"kind": "left or center", "get": lambda: "left" if reg(EXPLORER, "TaskbarAl", 1) == 0 else "center", "set": lambda v: (reg_set(EXPLORER, ("TaskbarAl",), 0 if v == "left" else 1), tell("TraySettings"))},
    "volume": {"kind": (0, 100), "unit": "%", "get": lambda: audio("get")["volume"], "set": lambda v: audio("volume", v)},
    "mute": {**YES, "get": lambda: audio("get")["mute"], "set": lambda v: audio("mute", int(v))},
    "mouse speed": {"kind": (1, 20), "get": lambda: spi_get(0x70), "set": lambda v: ctypes.windll.user32.SystemParametersInfoW(0x71, 0, ctypes.c_void_p(v), 3)},
    "scroll lines": {"kind": (1, 20), "get": lambda: spi_get(0x68), "set": lambda v: ctypes.windll.user32.SystemParametersInfoW(0x69, v, None, 3)},
    "screen off after": {"kind": (0, 600), "unit": " minutes (0: never)", "get": lambda: power("SUB_VIDEO", "VIDEOIDLE"), "set": lambda v: power("SUB_VIDEO", "VIDEOIDLE", v)},
    "sleep after": {"kind": (0, 600), "unit": " minutes (0: never)", "get": lambda: power("SUB_SLEEP", "STANDBYIDLE"), "set": lambda v: power("SUB_SLEEP", "STANDBYIDLE", v)},
    "wallpaper": {"kind": "the full path of a picture", "get": wallpaper, "set": wallpaper},
}


def tidy(s, v):
    """The value in the form this setting takes, or an error that says what it takes."""
    k = s["kind"]
    if s.get("kind") == "on or off":
        t = str(v).strip().lower()
        if t in ("on", "true", "yes", "1"):
            return True
        if t in ("off", "false", "no", "0"):
            return False
    elif isinstance(k, tuple):
        m = re.fullmatch(r"\s*(\d{1,4})(\.0+)?\s*(%|min(ute)?s?)?\s*", str(v))
        if m and k[0] <= int(m[1]) <= k[1]:
            return int(m[1])
        raise SettingError(f"that takes a whole number from {k[0]} to {k[1]}")
    elif k == "left or center":
        t = str(v).strip().lower().replace("centre", "center")
        if t in ("left", "center"):
            return t
    elif str(v or "").strip():
        return str(v).strip().strip('"')
    raise SettingError(f"that takes: {k}")


def words(s, v):
    return ("on" if v else "off") if s["kind"] == "on or off" else f"{v}{s.get('unit', '')}" if v != "" else "(none)"


def packaged():
    """Inside another app's container, Windows keeps changes to itself: then nothing must be claimed to have changed."""
    n = wt.UINT(0)
    return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), None) != 15700


def tool(args, by, call_id=None):
    """-> (text for the model, failed, private)"""
    do, name = args.get("do") or "read", " ".join(str(args.get("name") or "").lower().split())
    try:
        if do == "open":
            if name not in PAGES:
                raise SettingError(f"only these pages can be opened: {', '.join(PAGES)}")
            os.startfile("ms-settings:" + PAGES[name])
            return f"The Settings page \"{name}\" is open on the PC. Alter does not change anything there; tell the person what to look for.", False, False
        if do == "read":
            if name and name not in SETTINGS:
                raise SettingError(f"no such setting; these can be read and changed: {', '.join(SETTINGS)}. These pages can be opened: {', '.join(PAGES)}")
            out = []
            for n in [name] if name else SETTINGS:
                try:
                    out.append(f"{n}: {words(SETTINGS[n], SETTINGS[n]['get']())}")
                except (SettingError, OSError, subprocess.TimeoutExpired) as e:
                    out.append(f"{n}: not known ({e})")
            return "\n".join(out), False, False
        if do != "set" or name not in SETTINGS:
            raise SettingError(f"these can be changed: {', '.join(SETTINGS)}. Anything else: open the page, if it is one of {', '.join(PAGES)}")
        s = SETTINGS[name]
        want, was = tidy(s, args.get("value")), s["get"]()
        if want == was or (name == "wallpaper" and os.path.normcase(want) == os.path.normcase(was)):
            return f"{name} is already {words(s, was)}. Nothing was changed.", False, False
        if packaged():
            raise SettingError("Alter was started from inside another app, where Windows would not really apply this. Restart Alter from its own shortcut")
        rows = [{"what": f"Set {name} to {words(s, want)}", "text": f"now: {words(s, was)}", "warn": ""}]
        ok = H.ask(rows[0]["what"] + f"\n   | {rows[0]['text']}", "a Windows setting", False, call_id, extra={"kind": "desktop", "cwd": "Windows settings", "goal": "", "steps": rows, "app": "Windows settings", "by": by}, key=uuid.uuid4().hex)[0] == "allow"
        if not ok:
            return "error: the person declined. Nothing was changed. Do not try it another way.", True, False
        s["set"](want)
        now = s["get"]()
        good = now == want or (name == "wallpaper" and os.path.normcase(str(now)) == os.path.normcase(want))
        return (f"DONE: {name} is now {words(s, now)} (it was {words(s, was)}; set it to that to go back)." if good else f"NOT AS ASKED: {name} reads {words(s, now)} after the change; it was {words(s, was)}."), not good, False
    except (SettingError, OSError, subprocess.TimeoutExpired) as e:
        return f"error: {e}", True, False
