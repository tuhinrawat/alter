"""Compare the checked-out branch to its upstream and explicitly fetch that upstream."""

import hashlib
import json
from pathlib import Path
import time

from git_push import fingerprint, remote_address, remote_command, shown_url, transport
from git_review import ReviewError, checked, head
from session_store import Checkpoint


def upstream(root, git):
    code, ref = git("symbolic-ref", "--quiet", "HEAD")
    branch = ref.rstrip("\r\n")
    if code or not branch.startswith("refs/heads/"):
        return None, "detached"
    rows = checked(git, "for-each-ref",
                   "--format=%(refname)%00%(upstream)%00%(upstream:remotename)%00%(upstream:remoteref)", branch)
    for row in rows.splitlines():
        ref, tracking, remote, source = row.split("\0")
        if ref != branch:
            continue
        if not (remote and remote != "." and tracking.startswith("refs/remotes/") and source.startswith("refs/heads/")):
            return None, "untracked"
        code, url = git("remote", "get-url", "--", remote)
        if code or not url.strip():
            return None, "untracked"
        address = remote_address(root, url.rstrip("\r\n"), "Fetch")
        target = {"branch": branch, "tracking": tracking, "remote": remote, "source": source, "address": address}
        return target, "tracked"
    return None, "unborn"


def record_path(project_dir, target):
    destination = {**target, "address": shown_url(target["address"])}
    key = hashlib.sha256(json.dumps(destination, sort_keys=True).encode()).hexdigest()
    return Path(project_dir) / "fetches" / (key + ".json")


def status(root, git, project_dir):
    try:
        target, state = upstream(root, git)
    except ReviewError:
        return {"state": "unavailable"}
    if not target:
        return {"state": state}
    try:
        last_checked = json.loads(record_path(project_dir, target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last_checked = None
    result = {"state": "waiting", "upstream": target["tracking"].removeprefix("refs/remotes/"),
              "target": fingerprint(root, target, ""), "last_checked": last_checked}
    code, counts = git("rev-list", "--left-right", "--count", f"{target['branch']}...{target['tracking']}", "--")
    fields = counts.split()
    if code or len(fields) != 2 or not all(field.isdecimal() for field in fields):
        missing, _ = git("show-ref", "--verify", "--quiet", target["tracking"])
        return result if missing else {**result, "state": "unavailable"}
    ahead, behind = map(int, fields)
    return {**result, "state": "tracked", "ahead": ahead, "behind": behind}


def fetch(root, git, project_dir, expected):
    target, _ = upstream(root, git)
    if not target or expected != fingerprint(root, target, ""):
        raise ReviewError("The branch or its upstream changed. Refresh Changes and try Fetch again.", 409)
    fetch_ref(git, target)
    record_fetch(project_dir, target)


def fetch_ref(git, target):
    tracking = target["tracking"]
    code, _ = git("symbolic-ref", "--quiet", tracking)
    if code == 0:
        raise ReviewError("This upstream uses a symbolic tracking ref. Update its tracking configuration in Git.", 409)
    options, alias, config = transport(git, target["address"])
    remote_command(git, target["address"], *options, "fetch", "--atomic", "--no-tags", "--no-prune", "--no-prune-tags",
                   "--no-recurse-submodules", "--no-auto-maintenance", "--no-write-fetch-head", "--refmap=",
                   alias, f"+{target['source']}:{tracking}", config=config)


def record_fetch(project_dir, target):
    path = record_path(project_dir, target)
    checkpoint = Checkpoint()
    try:
        path.parent.mkdir(exist_ok=True)
        checkpoint.write(path, *checkpoint.snapshot(time.time()))
    except OSError as error:
        raise ReviewError("Fetched the upstream. Alter could not save the time of the check.", 500) from error


def branch_ref(git, name):
    if not isinstance(name, str) or not name or name.startswith("-") or "\0" in name or name.startswith("refs/"):
        raise ReviewError("Enter a branch name.")
    ref = "refs/heads/" + name
    if git("check-ref-format", ref)[0]:
        raise ReviewError("Enter a valid branch name.")
    return ref


def set_upstream(root, git, project_dir, local_branch, remote, branch):
    current = head(git)
    if not current["head"] or current["ref"] != branch_ref(git, local_branch):
        raise ReviewError("The checked-out branch changed. Reopen Set upstream.", 409)
    if not isinstance(remote, str) or remote not in checked(git, "remote").splitlines():
        raise ReviewError("Select a configured remote.")
    source = branch_ref(git, branch)
    tracking = f"refs/remotes/{remote}/{branch}"
    if git("check-ref-format", tracking)[0]:
        raise ReviewError("This remote does not have a standard tracking name.")
    url = checked(git, "remote", "get-url", "--", remote).rstrip("\r\n")
    address = remote_address(root, url, "Set upstream")
    target = {"branch": current["ref"], "tracking": tracking, "remote": remote, "source": source, "address": address}
    fetch_ref(git, target)
    if head(git)["ref"] != current["ref"]:
        raise ReviewError("The checked-out branch changed. Reopen Set upstream.", 409)
    checked(git, "branch", f"--set-upstream-to={tracking}", "--", local_branch)
    record_fetch(project_dir, target)
