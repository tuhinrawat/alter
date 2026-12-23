"""Prepare and create a reviewed GitHub draft from an already published branch."""

import os
import re
import shutil
import subprocess

from git_incoming import GIT, change_summary
from git_push import OID, destination, fingerprint, outgoing_commits, remote_command, shown_url, transport
from git_review import ReviewError, checked
from git_sync import branch_ref


GITHUB_REPO = re.compile(r"(?:https://github\.com/|ssh://(?:git@)?github\.com/|(?:git@)?github\.com:)([\w.-]+/[\w.-]+)/?", re.ASCII)


def plan(root, git, values):
    head_branch, base_branch = values.get("head"), values.get("base")
    base_ref = branch_ref(git, base_branch)
    head_ref = branch_ref(git, head_branch)
    if head_ref == base_ref:
        raise ReviewError("Choose different source and base branches for the pull request.")
    remote = destination(root, git, values.get("remote"), head_branch)
    address = remote["address"]
    match = GITHUB_REPO.fullmatch(shown_url(address))
    if not match:
        raise ReviewError("Choose a GitHub.com remote to create a draft pull request.")
    repository = match[1].removesuffix(".git")
    if any(part in ("", ".", "..") for part in repository.split("/")):
        raise ReviewError("Choose a valid GitHub repository.")
    options, alias, config = transport(git, address)
    refs = remote_command(git, address, *options, "ls-remote", "--refs", alias, base_ref, head_ref, config=config)
    advertised = {fields[1]: fields[0] for row in refs.splitlines() if len(fields := row.split("\t")) == 2 and OID.fullmatch(fields[0])}
    if advertised.get(head_ref) != remote["head"]:
        raise ReviewError("The selected GitHub branch must contain the current local commit. Review and push that commit first.", 409)
    base = advertised.get(base_ref)
    if not base:
        raise ReviewError("GitHub did not advertise the selected base branch.", 409)
    return {**remote, "repository": repository, "base_branch": base_branch, "base": base}, (options, alias, config)


def preview(root, git, values, commit_test):
    draft, (options, alias, config) = plan(root, git, values)
    base, tip = draft["base"], draft["head"]
    if git(*GIT, "cat-file", "-e", base + "^{commit}")[0]:
        remote_command(git, draft["address"], *options, "fetch", "--no-write-fetch-head", "--no-tags", "--no-prune",
                       "--no-prune-tags", "--no-auto-maintenance", "--no-recurse-submodules", "--refmap=",
                       alias, "refs/heads/" + draft["base_branch"], config=config)
    code, output = git(*GIT, "merge-base", base, tip)
    ancestor = output.strip()
    if code or not OID.fullmatch(ancestor):
        raise ReviewError("The into and from branches must share Git history. Fetch the latest branches and try again.", 409)
    commits = outgoing_commits(git, base, tip)
    if not commits:
        raise ReviewError("The base branch already contains these commits.", 409)
    summary = change_summary(git, ancestor, tip).strip()
    tests = []
    for commit in commits[-20:]:
        result = commit_test(commit["hash"])
        label = result["status"].replace("_", " ").capitalize() if result else "No recorded commit test"
        if result and type(result.get("count")) is int:
            label += f" ({result['count']} tests)"
        tests.append(f"- `{commit['short']}` {label}")
    notes = [f"- `{commit['short']}` {commit['subject']}" for commit in commits[-20:]]
    if len(commits) > 20:
        notes.insert(0, f"Showing the last 20 of {len(commits)} outgoing commits.")
    body = "## Summary\n\n" + "\n".join(notes)
    if summary:
        body += "\n\n## Changed files\n\n" + "\n".join("    " + line for line in summary.splitlines())
    body += "\n\n## Recorded commit tests\n\n" + "\n".join(tests)
    return {"repository": draft["repository"], "head": draft["branch"], "base": draft["base_branch"], "tip": tip,
            "token": fingerprint(root, draft, base), "title": (commits[-1]["subject"] or draft["branch"])[:200], "body": body}


def create(root, git, values, no_window):
    title, body = values.get("title"), values.get("body")
    if not isinstance(title, str) or not title.strip() or len(title) > 256 or "\0" in title:
        raise ReviewError("Enter a draft title of 256 characters or fewer.")
    if not isinstance(body, str) or len(body) > 65000 or "\0" in body:
        raise ReviewError("Use a draft description of 65,000 characters or fewer.")
    gh = shutil.which("gh")
    if not gh:
        raise ReviewError("Install GitHub CLI and sign in with gh auth login to create GitHub drafts.", 409)
    draft, _ = plan(root, git, values)
    if values.get("token") != fingerprint(root, draft, draft["base"]):
        raise ReviewError("The reviewed GitHub branches changed. Review the draft again.", 409)
    repo = draft["repository"]
    args = [gh, "pr", "create", "--draft", f"--repo=github.com/{repo}", f"--head={draft['branch']}",
            f"--base={draft['base_branch']}", f"--title={title.strip()}", "--body-file=-"]
    try:
        result = subprocess.run(args, cwd=root, input=body, encoding="utf-8", errors="replace", capture_output=True,
                                env={**os.environ, "GH_PROMPT_DISABLED": "1"}, timeout=60, creationflags=no_window)
    except subprocess.TimeoutExpired as error:
        raise ReviewError("GitHub CLI timed out. Check GitHub for the draft before retrying.", 409) from error
    pattern = re.compile(rf"https://github\.com/{re.escape(repo)}/pull/\d+", re.IGNORECASE)
    url = next((line for row in result.stdout.splitlines() if pattern.fullmatch(line := row.strip())), "")
    if not url:
        detail = result.stderr.strip()[-600:]
        if result.returncode and detail:
            raise ReviewError(detail, 409)
        raise ReviewError("GitHub CLI did not return the draft link. Check GitHub before retrying.", 409)
    return {"url": url}
