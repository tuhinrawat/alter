"""Review an explicit branch update and push the reviewed commit to that destination."""

import hmac
import json
import os
import re
import secrets
import subprocess
import uuid
from urllib.parse import urlsplit

from git_review import ReviewError, checked, git_path, head


OID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
URL = re.compile(r"(?:https?|ssh|git|file)://[^\s'\"]+", re.IGNORECASE)
PROTOCOLS = ("file", "https", "http", "ssh", "git")
REVIEW_KEY = secrets.token_bytes(32)


class RemoteError(ReviewError):
    def __init__(self, output):
        super().__init__(output.strip()[-1000:] or "Git could not update or read the remote.", 409)
        self.rejected = any(line.startswith("!\t") and line.split("\t")[-1].startswith(
            ("[rejected]", "[remote rejected]")) for line in output.splitlines())


def targets(git):
    current = head(git)
    if not current["ref"].startswith("refs/heads/") or not current["head"]:
        raise ReviewError("Check out a local branch with a commit before reviewing a push.", 409)
    remotes = checked(git, "remote").splitlines()
    if not remotes:
        raise ReviewError("Add a Git remote before reviewing a push.", 409)
    values = checked(git, "for-each-ref", "--format=%(push:remotename)%00%(push:remoteref)%00%(upstream:remotename)%00%(upstream:remoteref)",
                     current["ref"]).rstrip("\r\n").split("\0")
    push, push_ref, upstream, upstream_ref = values if len(values) == 4 else ("", "", "", "")
    local_branch = current["ref"].removeprefix("refs/heads/")
    remote = next((name for name in (push, upstream, "origin", *remotes) if name in remotes), remotes[0])
    branch = push_ref if remote == push and push_ref else upstream_ref if remote == upstream else ""
    return {"remotes": remotes, "remote": remote, "branch": branch.removeprefix("refs/heads/") or local_branch,
            "local_branch": local_branch, "head": current["head"]}


def shown_url(address):
    if "://" not in address:
        return address
    try:
        parts = urlsplit(address)
    except ValueError:
        return "(remote URL)"
    host = parts.netloc.rsplit("@", 1)[-1]
    return f"{parts.scheme}://{host}{parts.path}"


def remote_address(root, address, action):
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*::", address) or (
            "://" in address and address.partition("://")[0].lower() not in PROTOCOLS):
        raise ReviewError(f"This remote uses a transport that {action} does not support.")
    scp_address = not os.path.splitdrive(address)[0] and re.match(r"^(?:[^@/:]+@)?(?:\[[^\]]+\]|[^/\\:]+):", address)
    if "://" not in address and not scp_address:
        return os.path.abspath(os.path.join(root, address))
    return address


def destination(root, git, remote, branch):
    if not isinstance(remote, str) or remote not in checked(git, "remote").splitlines():
        raise ReviewError("Select a configured Git remote.")
    if not isinstance(branch, str) or not branch or branch.startswith("refs/") or "\0" in branch:
        raise ReviewError("Enter a destination branch name.")
    ref = "refs/heads/" + branch
    code, _ = git("check-ref-format", ref)
    if code:
        raise ReviewError("Enter a valid destination branch name.")
    urls = checked(git, "remote", "get-url", "--push", "--all", "--", remote).splitlines()
    if len(urls) != 1 or not urls[0]:
        raise ReviewError("Choose a remote with a single push destination.", 409)
    address = remote_address(root, urls[0], "Review push")
    current = head(git)
    if not current["ref"].startswith("refs/heads/") or not OID.fullmatch(current["head"]):
        raise ReviewError("Check out a local branch with a commit before reviewing a push.", 409)
    return {"head": current["head"], "local_ref": current["ref"], "remote": remote, "branch": branch,
            "ref": ref, "address": address}


def transport(git, address):
    # Rewrite the synthetic URL once, so an already resolved address is not rewritten again.
    alias = "alter-review-" + uuid.uuid4().hex
    pin = "alter-pinned:" + alias
    options = ["--no-replace-objects", "-c", "protocol.allow=never"]
    for protocol in PROTOCOLS:
        options.extend(("-c", f"protocol.{protocol}.allow=always"))
    config = {f"remote.{alias}.url": pin, f"remote.{alias}.pushurl": pin, f"url.{address}.insteadOf": pin}
    effective = remote_command(git, address, *options, "ls-remote", "--get-url", alias,
                               redact=False, config=config).rstrip("\r\n")
    if effective != address:
        raise ReviewError("Git rewrites the destination again. Review the remote URL in Git.", 409)
    return options, alias, config


def remote_command(git, address, *args, redact=True, config=None):
    try:
        code, output = git(*args, config=config)
    except subprocess.TimeoutExpired as error:
        raise ReviewError("The Git remote did not respond in time. Review its current state before trying again.", 409) from error
    if code or redact:
        output = URL.sub(lambda match: shown_url(match[0]), output.replace(address, shown_url(address)))
    if code:
        raise RemoteError(output)
    return output


def fingerprint(root, plan, tip):
    payload = json.dumps({"project": root, **plan, "tip": tip}, sort_keys=True).encode()
    return hmac.digest(REVIEW_KEY, payload, "sha256").hex()


def require_fast_forward(root, git, plan, tip):
    if tip:
        grafts = os.environ.get("GIT_GRAFT_FILE") or git_path(root, git, "info/grafts")
        if os.path.isfile(grafts) and os.path.getsize(grafts):
            raise ReviewError("Legacy Git grafts prevent checking the original commit ancestry.", 409)
        code, _ = git("--no-replace-objects", "merge-base", "--is-ancestor", tip, plan["head"])
        if code:
            raise ReviewError("Fetch and reconcile the remote branch in Git before reviewing this push.", 409)


def outgoing_commits(git, tip, head_commit):
    span = tip + ".." + head_commit if tip else head_commit
    history = checked(git, "--no-replace-objects", "log", "--reverse", "-z", "--format=%H%x00%h%x00%s", span, "--").split("\0")
    return [{"hash": commit, "short": short, "subject": subject}
            for commit, short, subject in zip(history[::3], history[1::3], history[2::3])]


def preview(root, git, remote, branch):
    plan = destination(root, git, remote, branch)
    options, alias, config = transport(git, plan["address"])
    # The result is a ref advertisement, not UI text. Compare only the selected destination ref.
    advertised = remote_command(git, plan["address"], *options, "ls-remote", "--refs", alias, plan["ref"], config=config)
    tip = next((item[:-len(plan["ref"]) - 1] for item in advertised.splitlines()
                if item.endswith("\t" + plan["ref"])), "")
    if tip and not OID.fullmatch(tip):
        raise ReviewError("Git returned an invalid destination commit.", 409)
    require_fast_forward(root, git, plan, tip)
    return {"remote": remote, "branch": branch, "url": shown_url(plan["address"]), "head": plan["head"],
            "local_branch": plan["local_ref"].removeprefix("refs/heads/"),
            "tip": tip, "token": fingerprint(root, plan, tip), "commits": outgoing_commits(git, tip, plan["head"])}


def reviewed_update(root, git, review):
    if not isinstance(review, dict) or not isinstance(review.get("tip"), str) or (
            review["tip"] and not OID.fullmatch(review["tip"])):
        raise ReviewError("Review the outgoing commits before pushing.", 409)
    plan = destination(root, git, review.get("remote"), review.get("branch"))
    tip = review["tip"]
    token = review.get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token) or not hmac.compare_digest(token, fingerprint(root, plan, tip)):
        raise ReviewError("The local branch or destination changed. Review the push again.", 409)
    if tip == plan["head"]:
        raise ReviewError("This branch is already up to date.", 409)
    require_fast_forward(root, git, plan, tip)
    return plan, tip


def push(git, plan, tip):
    options, alias, config = transport(git, plan["address"])
    # The pinned source is a descendant of the reviewed tip. The lease rejects any other remote tip.
    output = remote_command(git, plan["address"], *options, "-c", "push.pushOption=", "push", "--porcelain",
                            "--no-follow-tags", "--recurse-submodules=no", f"--force-with-lease={plan['ref']}:{tip}",
                            alias, f"{plan['head']}:{plan['ref']}", config=config)
    for line in output.splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[1].endswith(":" + plan["ref"]):
            if fields[0] == "=":
                return "up_to_date"
            if fields[0] in (" ", "*", "+"):
                return "pushed"
    raise ReviewError("Git did not report the branch update. Review its current state before trying again.", 409)
