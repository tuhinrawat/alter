"""Review pinned incoming commits and manage a native Git merge from Changes."""

import hashlib
import re

from git_push import OID, fingerprint, outgoing_commits
from git_review import ReviewError, checked, git_path, head, status
from git_sync import upstream


GIT = ("--no-replace-objects", "-c", "submodule.recurse=false")
DIFF = (*GIT, "diff", "--no-ext-diff", "--no-textconv", "--no-renames")


def incoming(root, git):
    target, _ = upstream(root, git)
    current = head(git)
    if not target or current["ref"] != target["branch"]:
        raise ReviewError("Set an upstream for the checked-out branch first.", 409)
    code, output = git("rev-parse", "--verify", target["tracking"] + "^{commit}")
    tip = output.strip()
    if code or not OID.fullmatch(tip):
        raise ReviewError("Fetch the upstream branch first.", 409)
    code, output = git(*GIT, "merge-base", current["head"], tip)
    base = output.strip()
    if code or not OID.fullmatch(base):
        raise ReviewError("Git could not find a common ancestor for these branches.", 409)
    return {**target, "head": current["head"], "base": base}, tip


def change_summary(git, base, tip):
    return checked(git, *DIFF, "--stat", base, tip, "--")[:24000]


def preview(root, git):
    plan, tip = incoming(root, git)
    commits = outgoing_commits(git, plan["head"], tip)
    diff = checked(git, *DIFF, plan["base"], tip, "--")
    _, files = status(git)
    return {"upstream": plan["tracking"].removeprefix("refs/remotes/"), "tip": tip,
            "token": fingerprint(root, plan, tip), "commits": commits,
            "mode": "fast_forward" if plan["base"] == plan["head"] else "merge",
            "clean": not files, "summary": change_summary(git, plan["base"], tip),
            "diff": diff[:200000], "truncated": len(diff) > 200000}


def start(root, git, expected):
    plan, tip = incoming(root, git)
    if expected != fingerprint(root, plan, tip):
        raise ReviewError("The branch or fetched commit changed. Review incoming commits again.", 409)
    if plan["base"] == tip:
        raise ReviewError("There are no incoming commits to apply.", 409)
    git_dir = git_path(root, git, ".")
    if any((git_dir / state).exists() for state in
           ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer")):
        raise ReviewError("Finish the Git operation already in progress.", 409)
    _, files = status(git)
    if files:
        raise ReviewError("Commit or set aside the working changes before bringing in incoming commits.", 409)
    if head(git) != {"ref": plan["branch"], "head": plan["head"]}:
        raise ReviewError("The checked-out branch changed. Review incoming commits again.", 409)
    fast_forward = plan["base"] == plan["head"]
    mode = ("--ff-only",) if fast_forward else ("--no-ff", "--no-commit")
    code, output = git(*GIT, "-c", "rerere.enabled=false", "merge", *mode, "--no-squash", "--no-autostash",
                       "--no-overwrite-ignore", "--no-edit", "--", tip)
    if merge_status(root, git):
        return {"state": "merging"}
    if code:
        raise ReviewError(output.strip()[-1000:] or "Git could not apply the incoming changes.", 409)
    if not fast_forward or head(git)["head"] != tip:
        raise ReviewError("Git changed the checkout during the operation. Refresh Changes to inspect it.", 409)
    return {"state": "fast_forwarded"}


def merge_status(root, git, include_summary=False):
    try:
        heads = git_path(root, git, "MERGE_HEAD").read_text(encoding="ascii").split()
    except FileNotFoundError:
        return None
    if not heads or not all(OID.fullmatch(commit) for commit in heads):
        raise ReviewError("Git's merge state could not be read.", 409)
    conflict_rows = checked(git, "ls-files", "--unmerged", "-z", binary=True).decode("utf-8", "surrogateescape")
    conflicts = {}
    for row in conflict_rows.split("\0")[:-1]:
        info, path = row.split("\t", 1)
        conflicts.setdefault(path, []).append(int(info.split()[-1]))
    current = head(git)
    result = {"token": fingerprint(root, current, " ".join(heads)), "conflicts": conflicts}
    if include_summary and not conflicts:
        result["summary"] = checked(git, *DIFF, "--cached", "--stat", "HEAD", "--")[:24000]
        raw = checked(git, *DIFF, "--cached", "--raw", "--no-abbrev", "-z", "HEAD", "--", binary=True)
        staged = hashlib.sha256(raw).hexdigest()
        result["finish_token"] = fingerprint(root, {**current, "staged": staged}, " ".join(heads))
    return result


def merge_action(root, git, body):
    action = body.get("action")
    merge = merge_status(root, git, include_summary=action == "finish")
    if not merge or merge["token"] != body.get("token"):
        raise ReviewError("The merge state changed. Refresh Changes first.", 409)
    if action == "abort":
        checked(git, *GIT, "merge", "--abort")
    elif action == "finish":
        if merge["conflicts"] or merge["finish_token"] != body.get("finish_token"):
            raise ReviewError("Resolve all conflicts and review the staged merge before finishing.", 409)
        if git(*DIFF, "--quiet", "--")[0]:
            raise ReviewError("Stage or set aside unstaged edits before committing the merge.", 409)
        checked(git, *GIT, "commit", "--no-edit")
    else:
        path = body.get("path")
        if not isinstance(path, str) or path not in merge["conflicts"] or action not in ("current", "incoming", "resolved"):
            raise ReviewError("Select a conflicted file and a resolution.", 409)
        if action != "resolved":
            stage = 2 if action == "current" else 3
            if stage not in merge["conflicts"][path]:
                raise ReviewError("That side deleted the file. Delete it explicitly and mark it resolved.", 409)
            side = "--ours" if stage == 2 else "--theirs"
            checked(git, *GIT, "--literal-pathspecs", "restore", "--worktree", side, "--", path)
        else:
            # Git reports leftover conflict markers in the worktree's diff.
            _, output = git(*DIFF, "--check", "--", path)
            if re.search(r"^.*:\d+: leftover conflict marker", output, re.MULTILINE):
                raise ReviewError("Remove the conflict markers from this file before marking it resolved.", 409)
        checked(git, *GIT, "--literal-pathspecs", "add", "-A", "--", path)
