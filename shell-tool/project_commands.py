"""Read conventional Run and Test entry points inside the selected Code project."""

import ast
import hashlib
import json
import os
import re
import shutil
import tomllib
from pathlib import Path

from agent_tools import ToolError, resolve

try:
    import yaml
except ImportError:
    yaml = None

SOURCE_LIMIT = 256 * 1024
ENTRY_LIMIT = 100
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,99}")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.*_+-]{0,39}")
COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
MISE_FILES = ("mise.toml", ".mise.toml", "mise.local.toml", ".mise.local.toml")
TASK_FILES = ("Taskfile.yml", "taskfile.yml", "Taskfile.yaml", "taskfile.yaml",
              "Taskfile.dist.yml", "taskfile.dist.yml", "Taskfile.dist.yaml", "taskfile.dist.yaml")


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


def conventional_commands(root):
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


def configuration(root, names):
    """Read only these fixed paths inside the project, with a size cap."""
    files = {}
    for name in names:
        try:
            path = Path(resolve(root, name))
            if path.is_file():
                files[name] = source(root, name)
        except (OSError, ToolError):
            continue
    return files


def first_configuration(root, names):
    for name in names:
        files = configuration(root, (name,))
        if files:
            return files
    return {}


def parse_config(files, *, toml=False):
    docs = []
    issues = []
    if not toml and yaml is None:
        return docs, ["YAML details are unavailable. Update Alter’s host libraries to list services and tasks."]
    errors = (ValueError, RecursionError) if toml else (ValueError, RecursionError, yaml.YAMLError)
    for name, data in files.items():
        try:
            if not data:
                raise ValueError
            if toml:
                doc = tomllib.loads(data.decode("utf-8-sig"))
            else:
                # BaseLoader only produces strings, lists and mappings, even for custom YAML tags.
                doc = yaml.load(data, Loader=yaml.BaseLoader)
            if not isinstance(doc, dict):
                raise ValueError
            docs.append((name, doc))
        except errors:
            issues.append(f"{name} is empty, unreadable, too large, or invalid.")
    return docs, issues


def entries(docs, section):
    result = {}
    for source_name, doc in docs:
        value = doc.get(section)
        if isinstance(value, dict):
            for name, spec in value.items():
                if isinstance(name, str) and name and len(name) <= 100:
                    result[name] = (source_name, spec)
    return result


def revision(files):
    fingerprint = hashlib.sha256()
    for name, data in files.items():
        fingerprint.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return fingerprint.hexdigest()[:24]


def requirements(label, executable, files, note, details, issues):
    return {"label": label, "executable": executable, "on_path": shutil.which(executable) is not None,
            "files": list(files), "note": note, "details": details, "issues": issues}


def discovery(root):
    commands = conventional_commands(root)
    tools = []

    def add(group, rev, key, label, command, origin):
        commands.append({"id": f"{rev}:{key}", "label": label, "command": command, "group": group,
                         "source": origin, "background": False})

    files = first_configuration(root, COMPOSE_FILES)
    if files:
        family = "docker-compose" if next(iter(files)).startswith("docker-compose") else "compose"
        files.update(first_configuration(root, (f"{family}.override.yaml", f"{family}.override.yml")))
        docs, issues = parse_config(files)
        services = entries(docs, "services")
        rev = "compose:" + revision(files)
        prefix = "docker compose" + "".join(f" -f {name}" for name in files)
        origin = ", ".join(files)
        for key, label, args in (
            ("validate", "Validate Compose configuration", "config --quiet"),
            ("build", "Build service images", "build"),
            ("up", "Start services (detached)", "up -d"),
            ("ps", "Show service status", "ps -a"),
            ("logs", "Show recent service logs", "logs --tail 100"),
            ("stop", "Stop services", "stop"),
        ):
            add("Docker Compose", rev, key, label, f"{prefix} {args}", origin)
        for name in sorted(services)[:ENTRY_LIMIT]:
            if NAME.fullmatch(name):
                add("Docker Compose", rev, f"logs:{name}", f"Logs for {name}", f"{prefix} logs --tail 100 {name}", origin)
        tools.append(requirements("Docker Compose", "docker", files,
                                  "Docker with the Compose plugin is required. Start the Docker engine for service operations.",
                                  ["Services declared here: " + ", ".join(sorted(services)[:ENTRY_LIMIT])] if services else [], issues))

    files = configuration(root, MISE_FILES)
    if files:
        docs, issues = parse_config(files, toml=True)
        rev = "mise:" + revision(files)
        add("mise", rev, "list", "List mise tasks", "mise tasks ls", ", ".join(files))
        for name, (origin, spec) in sorted(entries(docs, "tasks").items())[:ENTRY_LIMIT]:
            if NAME.fullmatch(name) and not (isinstance(spec, dict) and spec.get("hide") is True):
                add("mise", rev, f"run:{name}", f"Run {name}", f"mise run {name}", origin)
        declared_tools = entries(docs, "tools")
        if declared_tools:
            add("mise", rev, "install", "Install declared mise tools", "mise install", ", ".join(files))
        details = []
        for name, (_, value) in sorted(declared_tools.items())[:ENTRY_LIMIT]:
            versions = value if isinstance(value, list) else [value]
            versions = [v.get("version") if isinstance(v, dict) else v for v in versions[:8]]
            known = [v for v in versions if isinstance(v, str) and VERSION.fullmatch(v)]
            details.append(name + (" · " + ", ".join(known) if known else " · see configuration"))
        tools.append(requirements("mise", "mise", files,
                                  "Uses your project’s mise environment. The task list also finds scripts outside the main config.",
                                  details, issues))

    files = first_configuration(root, TASK_FILES)
    if files:
        files.update(first_configuration(root, ("Taskfile.override.yml", "Taskfile.override.yaml")))
        docs, issues = parse_config(files)
        rev = "task:" + revision(files)
        # Run from the project root so Task can apply its standard override and include rules.
        add("Taskfile", rev, "list", "List public Taskfile tasks", "task --list-all", ", ".join(files))
        for name, (origin, spec) in sorted(entries(docs, "tasks").items())[:ENTRY_LIMIT]:
            if NAME.fullmatch(name) and not (isinstance(spec, dict) and str(spec.get("internal")).lower() == "true"):
                add("Taskfile", rev, f"run:{name}", f"Run {name}", f"task {name}", origin)
        tools.append(requirements("Taskfile", "task", files,
                                  "Uses Go Task. Listing tasks can show commands from included Taskfiles.", [], issues))
    return {"commands": commands, "requirements": tools}


def discover(root):
    return discovery(root)["commands"]
