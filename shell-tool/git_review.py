"""Prepare a Git tree for review and commit it without consuming unrelated staged edits."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


class ReviewError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def checked(git, *args, **kwargs):
    code, output = git(*args, **kwargs)
    if code:
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        raise ReviewError(output.strip()[-800:] or "Git could not complete the request.")
    return output


def status(git):
    data = checked(git, "--no-optional-locks", "status", "--porcelain=v1", "-z", "-b", "-uall", "--no-renames", binary=True)
    fields = data.decode("utf-8", "surrogateescape").split("\0")
    branch = fields[0][3:].split("...")[0]
    return branch, [{"code": row[:2], "path": row[3:]} for row in fields[1:] if len(row) > 3]


def git_path(root, git, name):
    return Path(root) / checked(git, "rev-parse", "--git-path", name).rstrip("\r\n")


def head(git):
    _, commit = git("rev-parse", "--verify", "-q", "HEAD")
    _, ref = git("symbolic-ref", "-q", "HEAD")
    return {"head": commit.strip(), "ref": ref.strip()}


@contextmanager
def index_lock(index):
    lockfile = index.with_name(index.name + ".lock")
    try:
        stream = lockfile.open("xb")
    except FileExistsError as error:
        raise ReviewError("Git is using this project's index. Wait for that operation to finish and try again.", 409) from error
    try:
        with stream:
            yield stream, lockfile
        os.replace(lockfile, index)
    except BaseException:
        lockfile.unlink(missing_ok=True)
        raise


def prepare(git, files, directory):
    if (not isinstance(files, list) or not files or
            any(not isinstance(path, str) or not path or "\0" in path for path in files) or len(set(files)) != len(files)):
        raise ReviewError("Select the files you want to commit.")
    git_dir = Path(checked(git, "rev-parse", "--absolute-git-dir").rstrip("\r\n"))
    if any((git_dir / name).exists() for name in
           ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer")):
        raise ReviewError("Finish the Git operation in progress before committing a file selection.", 409)
    if checked(git, "ls-files", "-u", "-z", binary=True):
        raise ReviewError("Resolve the Git conflicts before committing.", 409)
    branch, current = status(git)
    if not set(files) <= {row["path"] for row in current}:
        raise ReviewError("The selected files have changed. Refresh Changes and review the selection again.", 409)

    snapshot = head(git)
    index = directory / "selection-index"
    spec = directory / "selected-paths"
    spec.write_bytes(b"\0".join(path.encode("utf-8", "surrogateescape") for path in files) + b"\0")
    paths = (f"--pathspec-from-file={spec}", "--pathspec-file-nul")
    checked(git, "read-tree", snapshot["head"] or "--empty", index=index)
    checked(git, "--literal-pathspecs", "add", "-A", *paths, index=index)
    tree = checked(git, "write-tree", index=index).strip()
    diff_args = ("diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv")
    base = (snapshot["head"],) if snapshot["head"] else ()
    changed = checked(git, *diff_args, "--name-only", "-z", *base, index=index, binary=True)
    actual = changed.decode("utf-8", "surrogateescape").split("\0")[:-1]
    if set(actual) != set(files):
        raise ReviewError("Some selections have no working-file changes. Review the updated file list.", 409)
    return {**snapshot, "tree": tree}, branch, actual, diff_args + base, index, paths


def preview(git, files):
    with tempfile.TemporaryDirectory(prefix="alter-review-") as directory:
        review, branch, actual, diff_args, index, _ = prepare(git, files, Path(directory))
        diff = checked(git, *diff_args, index=index)
        return {"review": review, "branch": branch, "files": actual, "diff": diff[:200000], "truncated": len(diff) > 200000}


def commit(root, git, files, reviewed, message):
    if not message:
        raise ReviewError("Write a commit message.")
    if "\0" in message:
        raise ReviewError("Remove the null character from the commit message.")
    if not isinstance(reviewed, dict) or not reviewed.get("tree"):
        raise ReviewError("Review the selected changes before committing.", 409)
    real_index = git_path(root, git, "index")
    with tempfile.TemporaryDirectory(prefix="alter-commit-", dir=real_index.parent) as directory:
        directory = Path(directory)
        with index_lock(real_index) as (stream, lockfile):
            review, _, _, _, selected_index, paths = prepare(git, files, directory)
            if review != reviewed:
                raise ReviewError("The files or branch changed after review. Review the selection again.", 409)
            carry = directory / "staged-index"
            if real_index.exists():
                shutil.copyfile(real_index, carry)
            else:
                checked(git, "read-tree", review["head"] or "--empty", index=carry)
            checked(git, "--literal-pathspecs", "restore", "--staged", f"--source={review['tree']}", *paths, index=carry)
            if head(git) != {k: review[k] for k in ("head", "ref")}:
                raise ReviewError("The branch changed after review. Review the selection again.", 409)
            with carry.open("rb") as f:
                shutil.copyfileobj(f, stream)
            stream.close()
            try:
                code, output = git("commit", "-m", message, index=selected_index)
            except subprocess.TimeoutExpired:
                code, output = 1, "Git timed out while committing."
            actual_head = head(git)
            if actual_head["head"] == review["head"]:
                raise ReviewError(output.strip()[-800:] or "Git did not create a commit.")
            actual_tree = checked(git, "rev-parse", "HEAD^{tree}").strip()
            warning = output.strip()[-800:] if code else ""
            if actual_tree != review["tree"]:
                checked(git, "--literal-pathspecs", "restore", "--staged", f"--source={actual_tree}", *paths, index=carry)
                shutil.copyfile(carry, lockfile)
                warning = "Git recorded a different tree during commit. Review the resulting commit."
    return {"ok": True, "output": output.strip()[-800:], "warning": warning}
