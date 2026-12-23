"""Update the two Windows checkouts and launch the shared workspace.

Run from the published main branch, including through Python's stdin.
"""
import http.client
import json
import os
from pathlib import Path
import subprocess
import time
import webbrowser

ROOTS = (Path(r"F:\alter"), Path(r"F:\Strata"))
OFFLINE_COMMIT = "c25504456fb5557acacde4153f294ace606428ce"
READINESS_FILES = ("switcher/switcher_polystrata.py", "shell-tool/desktop/tests/test_switcher.py")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, text=True,
                          stdout=subprocess.PIPE).stdout.strip()


def checkouts():
    plans = []
    for repo in ROOTS:
        git(repo, "fetch", "origin", "main")
        branch = git(repo, "branch", "--show-current")
        head = git(repo, "rev-parse", "HEAD")
        target = git(repo, "rev-parse", "FETCH_HEAD")
        if branch != "main":
            raise RuntimeError(f"Open branch main in {repo} before updating.")
        if head != OFFLINE_COMMIT and git(repo, "merge-base", head, target) != head:
            raise RuntimeError(f"{repo} has local commits. Its branch needs a manual merge.")
        plans.append((repo, head, target))
    for repo, head, target in plans:
        if head == OFFLINE_COMMIT:
            backup = time.strftime("before-workspace-%Y%m%d-%H%M%S")
            git(repo, "branch", backup, head)
            if git(repo, "status", "--porcelain", "--", *READINESS_FILES):
                git(repo, "stash", "push", "-m", backup, "--", *READINESS_FILES)
                print(f"{repo} saved the local readiness edits in stash {backup}.")
            # The published implementation supersedes the earlier offline commit.
            # Keep that branch available and let Git move main only from its known tip.
            git(repo, "rebase", "--onto", target, head)
            print(f"{repo} kept its previous revision on {backup}.")
        else:
            git(repo, "merge", "--ff-only", target)
        print(f"{repo} is at {git(repo, 'rev-parse', '--short', 'HEAD')}.")


def request(port, path, method="GET"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        headers = {"X-Strata-Switcher": "1", "Origin": f"http://127.0.0.1:{port}"} if method == "POST" else {}
        conn.request(method, path, headers=headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def restart(port, root):
    switcher = root / "switcher" / "switcher.py"
    host = root / "shell-tool" / "terminal_host.py"
    # Enumerate all listeners before stopping any process. A different service is a blocker.
    command = (f"$owners = @(Get-NetTCPConnection -State Listen -LocalPort {port},8092 "
               "-ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique); "
               "$procs = @(foreach ($id in $owners) { Get-CimInstance Win32_Process -Filter ('ProcessId=' + $id) }); "
               "ConvertTo-Json -InputObject $procs -Compress")
    found = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", command], text=True)
    processes = []
    for proc in json.loads(found or "[]"):
        pid = proc["ProcessId"]
        line = (proc.get("CommandLine") or "").casefold()
        if str(switcher).casefold() in line:
            processes.append((pid, False))
        elif str(host).casefold() in line:
            processes.append((pid, True))
        else:
            raise RuntimeError(f"Port {port} or 8092 is owned by an unexpected process (PID {pid}).")
    for pid, tree in processes:
        subprocess.run(["taskkill.exe", "/PID", str(pid), *(["/T"] if tree else []), "/F"], check=True)
    python = root / "terminal" / "current" / "python" / "python.exe"
    log_path = switcher.parent / "workspace-startup.log"
    with log_path.open("ab") as log:
        process = subprocess.Popen([str(python), "-B", str(switcher)], cwd=switcher.parent,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
    for _ in range(40):
        if process.poll() is not None:
            break
        try:
            code, page = request(port, "/alter/")
            if code == 200 and b"richtext-code.js" in page and b"/alter/workspace.js" in page:
                return
        except OSError:
            pass
        time.sleep(.25)
    raise RuntimeError(f"Switcher did not serve the full Alter page. See {log_path}.")


def main():
    if os.name != "nt":
        raise RuntimeError("Run this update on the Windows Alter PC.")
    checkouts()
    root = ROOTS[-1]
    config_file = root / "alter.json"
    config = json.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.is_file() else {}
    port = int(config.get("switcher_port") or 8091)
    if not 0 < port < 65536 or port == 8092:
        raise RuntimeError("The configured Switcher port is invalid.")
    python = root / "terminal" / "current" / "python" / "python.exe"
    subprocess.run([str(python), "-I", "-B", str(root / "ui-patch" / "apply_ui_patch.py")], check=True)
    restart(port, root)
    code, body = request(port, "/api/terminal", "POST")
    if code != 200 or not json.loads(body).get("ok"):
        raise RuntimeError("Switcher could not start the Alter terminal and Code host.")
    if request(8092, "/health")[0] != 200:
        raise RuntimeError("The Alter terminal and Code host did not pass its health check.")
    url = f"http://127.0.0.1:{port}/alter/"
    print(f"Alter is ready at {url}")
    webbrowser.open(url)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Update stopped: {exc}") from exc
