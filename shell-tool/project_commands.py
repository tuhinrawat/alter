"""Read conventional Run and Test entry points inside the selected Code project."""

import ast
import json
import os
from pathlib import Path

from agent_tools import ToolError, resolve

SOURCE_LIMIT = 256 * 1024


def source(root, relative):
    try:
        path = Path(resolve(root, relative))
        if path.is_file():
            with path.open("rb") as stream:
                data = stream.read(SOURCE_LIMIT + 1)
            if len(data) <= SOURCE_LIMIT:
                return data
    except (OSError, ToolError):
        pass
    return b""


def has_unittest(root, folder):
    try:
        with os.scandir(resolve(root, folder)) as entries:
            for index, entry in enumerate(entries):
                if index >= 512:
                    break
                if not (entry.name.startswith("test") and entry.name.endswith(".py")):
                    continue
                try:
                    tree = ast.parse(source(root, os.path.join(folder, entry.name)))
                except (SyntaxError, ValueError, RecursionError):
                    continue
                if any((isinstance(node, ast.Import) and any(a.name.split(".")[0] == "unittest" for a in node.names))
                       or (isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "unittest")
                       for node in tree.body):
                    return True
    except (OSError, ToolError):
        pass
    return False


def discover(root):
    commands = []
    if has_unittest(root, "."):
        commands.append({"id": "unittest", "label": "Python tests", "command": "python -B -m unittest -v",
                         "background": False})
    if has_unittest(root, "tests"):
        commands.append({"id": "unittest-tests", "label": "Python tests in tests/",
                         "command": "python -B -m unittest discover -s tests -v", "background": False})
    try:
        package = json.loads(source(root, "package.json"))
    except (ValueError, RecursionError):
        package = {}
    scripts = package.get("scripts") if isinstance(package, dict) else None
    if isinstance(scripts, dict):
        for name, label, background in (("test", "Node tests", False), ("build", "Node build", False),
                                        ("dev", "Node development server", True), ("start", "Node start", True),
                                        ("preview", "Node preview", True)):
            script = scripts.get(name)
            if isinstance(script, str) and script.strip():
                commands.append({"id": f"npm-{name}", "label": label, "command": f"npm.cmd run {name}",
                                 "background": background})
    return commands
