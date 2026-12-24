"""alter_paths.py - where Alter and Strata live on this PC. Every Alter component imports this; nothing else hard-codes a path.

Alter is the folder that holds this file (the repository checkout). Machine-specific choices are in alter.json next to it
(made by install.ps1, never committed); every key is optional:
  {"python": "C:\\\\Python312\\\\python.exe",          the Python that runs Alter's tool servers (the same in every model config)
   "strata_data": "D:\\\\Strata",                      Strata's data folder (the one with terminal\\current\\bin\\strata.cmd);
                                                     default: this folder, then %LOCALAPPDATA%\\Strata
   "strata_home": "%LOCALAPPDATA%\\\\Strata",          Strata's install (components\\control\\<version>\\serve\\web, install\\, launch\\)
   "model_roots": ["D:\\\\Strata\\\\models"]}            folders with models, each a `strata launch --data-dir`
In the Switcher, "polystrata_dir" can point to a PolyStrata source checkout. The default is a sibling
folder named PolyStrata.

Data Alter keeps (chats, project sessions, frontier logs, Remote keys) stays inside the Alter folder and is git-ignored.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(ROOT, "alter.json")


def _config():
    try:
        with open(CONFIG_FILE, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CFG = _config()


def here(*parts):
    return os.path.join(ROOT, *parts)


HOST = here("shell-tool")            # terminal / Code mode / frontier / integrations / Remote endpoints (127.0.0.1:8092)
UI = here("ui-patch")                # the page add-ons
TURBO = here("turbo")                # the self-repair ("Alter guard")
SWITCHER = here("switcher")          # the model switcher (127.0.0.1:SWITCHER_PORT)
REMOTE = here("remote")              # Alter Remote: gateway, home-screen app, keys (git-ignored)
INTEGRATIONS = here("integrations")  # catalog (committed) + your installed connectors and skills (git-ignored)
EXA_MCP_URL = "https://mcp.exa.ai/mcp"
CHATS = here("chats")
PROJECTS = here("projects")
PROJECTS_DATA = here("projects-data")

STRATA_HOME = os.path.expandvars(CFG.get("strata_home") or r"%LOCALAPPDATA%\Strata")
STRATA_DATA = os.path.expandvars(CFG.get("strata_data") or (ROOT if os.path.isdir(here("terminal")) else STRATA_HOME))
MODEL_ROOTS = [os.path.expandvars(p) for p in (CFG.get("model_roots") or [os.path.join(STRATA_DATA, "models")])]


# The model switcher's port. 8091 by default: NVIDIA's NOCA router always uses 8090. "switcher_port" in alter.json overrides.
SWITCHER_PORT = int(CFG.get("switcher_port") or 8091)
SWITCHER_URL = f"http://127.0.0.1:{SWITCHER_PORT}"


def _python():
    exe = CFG.get("python") or sys.executable
    d, name = os.path.split(exe)
    return os.path.join(d, "python.exe") if name.lower() == "pythonw.exe" else exe


PYTHON = _python()                                       # console Python, used in Strata's configs for tool servers
PYTHONW = os.path.join(os.path.dirname(PYTHON), "pythonw.exe")
if not os.path.exists(PYTHONW):
    PYTHONW = PYTHON


def add_to_path():
    """Make alter_paths importable for a script started with `python -I` from a subfolder."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
