"""Content identifiers for the Alter files loaded by a running installation."""

from hashlib import sha256
from pathlib import Path


def revision(root, files):
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def host_revision(root):
    root = Path(root)
    host = root / "shell-tool"
    return revision(root, [root / "alter_paths.py", root / "deployment.py", *host.glob("*.py"), *host.glob("desktop/*.py")])
