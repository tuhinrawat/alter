"""terminal_host.py - the persistent terminal behind Strata's chat shell tool.

One long-lived PowerShell session: variables, $env: settings, functions, loaded modules and the current folder carry over
from command to command, as in Claude Code's terminal. It runs as its own background process, so it survives model switches
(Strata restarts its tool servers then); it exits after IDLE_EXIT_S with nothing to do.

Every command waits for the person's Run / Deny click in the chat page. Background jobs (long builds, servers, downloads)
run in their own PowerShell with their output in a log the model can read back.

HTTP on 127.0.0.1:8092 (Host checked against DNS rebinding):
  for the chat page (Origin must be the Strata page):  GET /pending  POST /decide  GET /terminal?since=N  POST /reset
  for shell_mcp.py (header X-Shell-Token from host.token):  POST /run  /job/read  /job/stop  /cancel
  GET /health (no data)
"""
import base64
import codecs
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.request
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)            # started with -I (no script folder on the path): load our own modules from here
sys.path.insert(1, os.path.join(HERE, "pylib"))    # the Anthropic SDK lives here (installed with pip --target)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import alter_paths as AP             # noqa: E402  ports and folders
import deployment                    # noqa: E402

try:
    HOST_REVISION = deployment.host_revision(AP.ROOT)
except OSError:
    HOST_REVISION = None

import agent                        # noqa: E402  Code mode
import managed_jobs                 # noqa: E402
import verification                 # noqa: E402
from command_output import Transcript, model_result, result_text  # noqa: E402
import frontier                     # noqa: E402  frontier models (OpenRouter, Claude API, Claude CLI)
import computer                     # noqa: E402  the Computer panel (its running task lives in memory: never hot-reloaded)
import brief                        # noqa: E402  the morning brief
import files                        # noqa: E402  finding and changing files
import pc_settings                  # noqa: E402  everyday Windows settings
import jobplan                      # noqa: E402
import workfolder                   # noqa: E402  the folder Chat works in, picked next to the message box
import design                       # noqa: E402  design mode: guide, templates and the review of a page (its rounds live in memory: never hot-reloaded)
import autoapprove                  # noqa: E402  the person's switch that answers every card with yes
import metrics                      # noqa: E402  what each request went through, for the Analytics panel  the plan of a longer job and its one yes (job_plan)
import prices                       # noqa: E402  daily prices and what they show (price_data)
import artifacts                    # noqa: E402  approved output links
import chapters                     # noqa: E402  chapter preview and file export
import chat_markdown                # noqa: E402  lint replies and preview approved file fixes
import reports                      # noqa: E402  Excel and Word files (make_report)
import learned                      # noqa: E402  lessons from its own work
import digest                       # noqa: E402  studies very long texts
import replies                      # noqa: E402  chat replies run here, not in the browser
import pages                        # noqa: E402  pages Qwen makes, shown in the Preview panel (the list lives in memory: never hot-reloaded)
import outbound                     # noqa: E402  the lock on what online tools may send (its state lives in memory: never hot-reloaded)
import notify                       # noqa: E402  Alter Remote: notifications (events live in memory: never hot-reloaded)
PORT = int(os.environ.get("SHELL_TOOL_PORT", "8092"))
PAGE_ORIGINS = {"http://127.0.0.1:8080", "http://localhost:8080",
                AP.SWITCHER_URL, f"http://localhost:{AP.SWITCHER_PORT}"}
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
TOKEN_FILE = os.path.join(HERE, "host.token" if PORT == 8092 else f"host-{PORT}.token")
LOG = os.path.join(HERE, "shell-tool.log")
JOBS_DIR = os.path.join(HERE, "jobs")
APPROVAL_TIMEOUT_S = 300
RUN_TIMEOUT_DEFAULT, RUN_TIMEOUT_MAX = 120, 600
DENY_MEMORY_S = 600
IDLE_EXIT_S = 6 * 3600
MAX_OUTPUT = 30000
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TOKEN = secrets.token_urlsafe(24)

lock = threading.RLock()
last_used = time.time()


def log(line):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def kill_tree(pid, *, timeout=None):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW, timeout=timeout)


transcript = Transcript(lock)


# ---------------------------------------------------------------- the persistent PowerShell
class Session:
    def __init__(self, cwd=None):
        self.p = None
        self.q = None
        self.cwd = cwd or workfolder.get() or os.path.expanduser("~")
        self.go_to = None              # the working folder was changed: move there before the next command
        self.run_lock = threading.Lock()
        self.started = 0
        self.start()

    def start(self, cwd=None):
        self.q = queue.Queue()
        self.p = subprocess.Popen(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                   "-Command", "-"], cwd=cwd or self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        q, out = self.q, self.p.stdout
        threading.Thread(target=lambda: [q.put(l) for l in iter(out.readline, b"")] + [q.put(None)], daemon=True).start()
        self._send("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8; "
                   "$ProgressPreference='SilentlyContinue'; $ConfirmPreference='None'")
        self.started = time.time()
        log(f"terminal started (pid {self.p.pid}) in {cwd or self.cwd}")

    def _send(self, line):
        self.p.stdin.write((line + "\n").encode("utf-8"))
        self.p.stdin.flush()

    def restart(self, why):
        try:
            kill_tree(self.p.pid)
        except Exception:
            pass
        log(f"terminal restarted: {why}")
        self.start()

    def close(self):
        with self.run_lock:
            if self.p.poll() is None:
                kill_tree(self.p.pid, timeout=8)
                self.p.wait(timeout=5)
            self.p.stdin.close()

    def run(self, command, timeout, entry, *, cwd=None, stopped=None, test_scope=None):
        with self.run_lock:
            if stopped is not None and stopped.is_set():
                return "Stopped before the command started.", -1, 0, False, cwd or self.cwd
            if self.p.poll() is not None:
                self.restart("the previous PowerShell had exited")
            if not cwd and self.go_to and os.path.isdir(self.go_to):
                b64 = base64.b64encode(self.go_to.encode("utf-8")).decode()
                self._send(f"Set-Location -LiteralPath ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')))")
                self.cwd, self.go_to = self.go_to, None
            test_paths = ()
            if verification.test_runner(command):
                start_folder = os.path.realpath(cwd or self.cwd)
                start_cwd = os.path.normcase(start_folder)
                transcript.update(entry, start_cwd=start_cwd)
                if test_scope and test_scope[0] == start_cwd:
                    test_paths = test_scope[1]
                    transcript.update(entry, test_files_start=verification.file_versions(start_folder, test_paths))
            marker = "__STRATA_DONE_" + uuid.uuid4().hex[:10]
            b64 = base64.b64encode(command.encode("utf-8")).decode()
            location = ""
            if cwd:
                folder = base64.b64encode(cwd.encode("utf-8")).decode()
                location = (f"Set-Location -LiteralPath ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{folder}'))) "
                            "-ErrorAction Stop; ")
            catch_exit = "$global:LASTEXITCODE=1; " if cwd else ""
            self._send(f"$__c=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')); $global:LASTEXITCODE=0; "
                       f"$__e=$Error.Count; try {{ {location}. ([ScriptBlock]::Create($__c)) *>&1 | ForEach-Object {{ "
                       f"if ($_ -is [Management.Automation.ErrorRecord] -and $_.FullyQualifiedErrorId -like 'NativeCommandError*') "
                       f"{{ $_.Exception.Message }} else {{ $_ }} }} | Out-String -Stream -Width 200 }} "
                       f"catch {{ {catch_exit}$_ | Out-String -Stream -Width 200 }}; "
                       f"$__n=@($Error | Select-Object -First ([Math]::Max(0, $Error.Count - $__e)) | "
                       f"Where-Object {{ $_.FullyQualifiedErrorId -notlike 'NativeCommandError*' }}).Count; "
                       f"'{marker} ' + $global:LASTEXITCODE + ' ' + $__n + ' ' + (Get-Location).ProviderPath")
            deadline = time.time() + timeout
            lines, code, errors = [], 0, 0
            while True:
                if stopped is not None and stopped.is_set():
                    self.restart("the project command was stopped")
                    return "\n".join([*lines, "Project command stopped."]), -1, 0, True, cwd or self.cwd
                try:
                    remaining = max(0.05, deadline - time.time())
                    raw = self.q.get(timeout=min(0.25, remaining) if stopped is not None else remaining)
                except queue.Empty:
                    if stopped is not None and time.time() < deadline:
                        continue
                    raw = "timeout"
                if raw == "timeout" or raw is None:
                    why = (f"the command was still running after {timeout} s" if raw == "timeout" else "PowerShell exited")
                    self.restart(why)
                    note = (f"\n[{why}, so the terminal was restarted: variables, functions and $env: settings from earlier "
                            f"commands are gone; the folder is back to {self.cwd}. For long tasks use background: true.]")
                    transcript.append(entry, note)
                    return "\n".join(lines) + note, -1, 1, True, self.cwd
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith(marker):
                    parts = line[len(marker):].strip().split(" ", 2)
                    try:
                        code, errors = int(parts[0]), int(parts[1])
                    except (ValueError, IndexError):
                        pass
                    if len(parts) > 2 and os.path.isdir(parts[2]):
                        self.cwd = parts[2]
                    if test_paths:
                        transcript.update(entry, test_files_end=verification.file_versions(start_folder, test_paths))
                    return "\n".join(lines), code, errors, False, self.cwd
                lines.append(line)
                transcript.append(entry, line + "\n")


session = None


# ---------------------------------------------------------------- background jobs
jobs = {}


def launch_job(command, cwd, output):
    script = ("$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + command)
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return subprocess.Popen(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                             "-EncodedCommand", enc], cwd=cwd, stdin=subprocess.DEVNULL, stdout=output,
                            stderr=subprocess.STDOUT, creationflags=NO_WINDOW)


def start_job(command, cwd, entry, *, owner=None, project=None, branch=None):
    os.makedirs(JOBS_DIR, exist_ok=True)
    jid = "job-" + uuid.uuid4().hex[:12]
    path = os.path.join(JOBS_DIR, jid + ".log")
    reported = managed_jobs.JobOutput(cwd, project)
    try:
        with open(path, "xb") as output:
            proc = launch_job(command, cwd, output)
    except (OSError, ValueError) as error:
        transcript.update(entry, status="failed", output=str(error), exit=1)
        raise
    job = {"id": jid, "command": command, "cwd": cwd, "proc": proc, "log": path, "started": time.time(),
           "entry": entry, "owner": owner, "branch": branch, "reported": reported,
           "stop_lock": threading.Lock()}
    with lock:
        jobs[jid] = job
        transcript.update(entry, status="background", job=jid)

    def watch():
        decode = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            with open(path, "rb") as stream:
                while True:
                    done = proc.poll() is not None
                    chunk = stream.read(65536)
                    if chunk or done:
                        text = decode.decode(chunk, final=done and not chunk)
                        with lock:
                            job["reported"].feed(text, final=done and not chunk)
                            transcript.append(entry, text.replace("\r\n", "\n"))
                    if not chunk:
                        if done:
                            break
                        time.sleep(0.25)
        except OSError as error:
            log(f"{jid} could not read its output: {error}")
            proc.wait()
        output = None
        try:
            output = open(path, encoding="utf-8", errors="replace")
            text = output.read()
        except OSError:
            if output is not None:
                output.close()
            output, text = None, entry["output"]
        transcript.complete(entry, text, proc.returncode, 0, False, time.time() - job["started"], cwd, owner, output=output)
        log(f"{jid} ended: exit {proc.returncode}")
    threading.Thread(target=watch, daemon=True).start()
    log(f"{jid} started in {cwd}")
    return jid


def stop_background_job(job):
    with job["stop_lock"]:
        proc = job["proc"]
        if proc is None or proc.poll() is not None:
            return
        try:
            kill_tree(proc.pid, timeout=8)
            proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("The background process could not be stopped.") from error
        job["stopped"] = True
        log(f"{job['id']} stopped")


def managed_runs():
    with lock:
        return managed_jobs.job_rows(list(jobs.values()))


def job_api(method, job_id):
    with lock:
        job = jobs.get(job_id)
    if not job:
        return 404, {"error": "This run is no longer available."}
    if method == "POST":
        if job["proc"] is None:
            return 409, {"error": "This command has already finished."}
        try:
            stop_background_job(job)
        except RuntimeError as error:
            return 409, {"error": str(error)}
        return 200, {"ok": True}
    if job["log"] is None:
        return 200, {"output": job["entry"]["output"]}
    try:
        with open(job["log"], "rb") as stream:
            end = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, end - 65536))
            tail = stream.read(65536).decode("utf-8", "replace")
    except OSError:
        return 404, {"error": "The job log is no longer available."}
    return 200, {"output": tail, "truncated": end > 65536}


def job_status(jid, lines, *, owner=None):
    job = jobs.get(jid)
    if not job or job["owner"] != owner or job["proc"] is None:
        return f"error: no background job {jid} in this session", True
    try:
        with open(job["log"], "rb") as r:
            text = r.read().decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        text = ""
    tail = "\n".join(text.splitlines()[-max(1, min(int(lines or 200), 2000)):])
    code = job["proc"].poll()
    state = "still running" if code is None else f"finished, exit code {code}"
    outcome = job["entry"].get("outcome")
    if outcome:
        if not transcript.available(outcome["transcript_id"], owner):
            outcome = {**outcome, "transcript_id": None}
        display = result_text(tail, outcome, MAX_OUTPUT, compact=owner is not None)
        header = f"[{jid}: {state}]\n"
        result = model_result(header + display, text, outcome, preview=f"\n{header.rstrip()}") if owner is not None else header + display
        return result, False
    return f"{tail}\n[{jid}: {state}, {time.time() - job['started']:.0f} s since start]", False


# ---------------------------------------------------------------- approvals
pending = {}        # id -> {"command", "cwd", "description", "background", "created", "event", "decision"}
denied = {}
by_call = {}        # the MCP request's call id -> approval id


def card_event(extra, decision, secs, covered=False, rid=""):
    e = extra or {}
    app = (e.get("app") or e.get("cwd")) if e.get("kind") in ("desktop", "outbound") else ""
    metrics.event(rid, "card", e.get("kind", "command"), secs=secs, decision=decision, covered=covered, app=app)


def ask(command, description, background, call_id, sess=None, extra=None, key=None):
    sess = sess or session
    force = (extra or {}).get("require_approval")
    asked_at = time.perf_counter()
    rid = metrics.request_id.get() or metrics.sole("code" if (extra or {}).get("session") else "chat")
    if not force and jobplan.covers(command, background, extra, None if sess is session else sess):          # on the card of the job plan the person said yes to
        log(f"covered by the plan: {command[:300]}")
        card_event(extra, "allow", 0, covered=True, rid=rid)
        return "allow", None if (extra or {}).get("kind") else transcript.add(id=uuid.uuid4().hex[:12], kind="run", command=command, cwd=sess.cwd, description=description + " (in the plan you approved)", status="running")
    key = ((extra or {}).get("session"), key or " ".join(command.split()).lower())
    if not force and (extra or {}).get("preapproved"):            # on the project's always-allow list (Code mode): no prompt
        entry = transcript.add(id=uuid.uuid4().hex[:12], kind="job" if background else "run", command=command, cwd=sess.cwd,
                               description=description + " (always allowed)", status="running")
        log(f"always-allowed in {sess.cwd}: {command}")
        return "allow", entry
    if not force and autoapprove.on() and not ((extra or {}).get("stopped") and extra["stopped"].is_set()):      # the person's own switch: every card is a yes
        log(f"approved automatically: {command[:300]}")
        card_event(extra, "allow", 0, covered="auto", rid=rid)
        return "allow", None if (extra or {}).get("kind", "command") != "command" else transcript.add(id=uuid.uuid4().hex[:12], kind="job" if background else "run", command=command, cwd=sess.cwd,
                                                                                                    description=description + " (approved automatically)", status="running")
    with lock:
        for k in [k for k, t in denied.items() if time.time() - t > DENY_MEMORY_S]:
            denied.pop(k, None)
        if key in denied and not force:
            log(f"auto-declined a repeat: {command}")
            return "repeat", None
        aid = uuid.uuid4().hex[:12]
        item = {"command": command, "cwd": sess.cwd, "description": description, "background": background,
                "created": time.time(), "event": threading.Event(), "decision": None, **(extra or {})}
        pending[aid] = item
        if call_id:
            by_call[call_id] = aid
        if item.get("stopped") and item["stopped"].is_set():      # stopped in the moment before this card was there: nobody is asked
            item["decision"] = "cancel"
            item["event"].set()
    entry = None
    if (extra or {}).get("kind", "command") == "command":
        entry = transcript.add(id=aid, kind="job" if background else "run", command=command, cwd=item["cwd"],
                               description=description, status="waiting")
    log(f"asked {aid} in {item['cwd']}{' (background)' if background else ''}: {command}")
    answered = item["event"].wait(APPROVAL_TIMEOUT_S)
    with lock:
        pending.pop(aid, None)
        by_call.pop(call_id, None)
        decision = item["decision"] if answered else "timeout"
        if decision == "deny":
            denied[key] = time.time()
    card_event(extra, decision, time.perf_counter() - asked_at, rid=rid)
    if decision != "allow" and entry is not None:
        transcript.update(entry, status={"deny": "denied", "cancel": "cancelled", "timeout": "not answered"}[decision])
        log(f"{decision} {aid}")
    return decision, entry


ONLINE = re.compile(r"https?:|ftps?:|\\\\\w|\b(curl|wget|iwr|irm|invoke-(webrequest|restmethod)|webclient|httpclient|start-bitstransfer|send-mailmessage|ssh|scp|sftp|ftp|nslookup|resolve-dnsname|test-netconnection|git\s+push|gh)\b", re.I)


def run_tool(args, call_id, sess=None, extra=None):
    text, failed, _ = run_tool_with_outcome(args, call_id, sess, extra)
    return text, failed


def run_tool_with_outcome(args, call_id, sess=None, extra=None, *, owner=None, cwd=None, test_scope=None, prepare=None):
    global last_used
    sess = sess or session
    last_used = time.time()
    command = str(args.get("command") or "").strip()
    if not command:
        return "error: no command given", True, None
    background = bool(args.get("background"))
    timeout = max(1, min(int(args.get("timeout_s") or RUN_TIMEOUT_DEFAULT), RUN_TIMEOUT_MAX))
    about = str(args.get("description") or "")[:300]
    if not (extra or {}).get("session") and outbound.holds_private() and ONLINE.search(command):
        about = "GOES ONLINE, and this chat has seen something from your accounts or apps: look at what is sent. " + about
    if cwd:
        extra = {**(extra or {}), "cwd": cwd}
    decision, entry = ask(command, about, background, call_id, sess, extra)
    if decision != "allow":
        why = {"repeat": "The person already declined this exact command a moment ago, so it was not shown again.",
               "deny": "The person declined to run this command.",
               "cancel": "The reply was stopped, so the command did not run.",
               "timeout": f"Nobody approved the command within {APPROVAL_TIMEOUT_S} s, so it did not run."}[decision]
        return (f"error: {why} Do not ask to run it again or try a different way to do the same thing; reply to the person "
                "without it and ask what they would like instead."), True, {"execution": "not_run", "reason": why}
    stopped = (extra or {}).get("stopped") if cwd else None
    if stopped is not None and stopped.is_set():
        transcript.update(entry, status="cancelled")
        return "Stopped before the command started.", True, {"execution": "not_run", "reason": "Stopped before the command started."}
    if prepare is not None:
        try:
            sess = prepare()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            reason = f"Could not prepare the commit checkout: {error}"
            transcript.update(entry, status="failed")
            return reason, True, {"execution": "not_run", "reason": reason}
    if cwd and (not os.path.isdir(cwd) or os.path.normcase(os.path.realpath(cwd)) != os.path.normcase(cwd)):
        transcript.update(entry, status="cancelled")
        return ("The approved project folder changed. Open Run & Test again.", True,
                {"execution": "not_run", "reason": "The approved project folder changed."})
    if background:
        start_folder = cwd or sess.cwd
        try:
            jid = start_job(command, start_folder, entry, owner=owner, project=(extra or {}).get("project"),
                            branch=(extra or {}).get("branch"))
        except (OSError, ValueError) as error:
            return (f"Could not start the background command: {error}", True,
                    {"execution": "not_run", "reason": "The background command could not start."})
        return (f"Started in the background as {jid} (in {start_folder}). Read its output with read_output(job_id=\"{jid}\"); "
                f"stop it with stop_job."), False, None
    transcript.update(entry, status="running")
    t0 = time.time()
    opts = {"cwd": cwd, "stopped": stopped} if cwd else {}
    if test_scope and verification.test_runner(command):
        opts["test_scope"] = test_scope
    text, code, errors, restarted, cwd_after = sess.run(command, timeout, entry, **opts)
    secs = time.time() - t0
    seen = [] if prepare is not None else pages.noticed(command + "\n" + text, t0,
        "code" if (extra or {}).get("session") else "chat", private=outbound.holds_private())
    preview = f"\n[{', '.join(os.path.basename(p) for p in seen)}: shown live in the Preview panel next to the chat]" if seen else ""
    evidence = None
    if owner is not None and verification.test_runner(command):
        # Session.run records the folder inside its run lock, after any pending move.
        evidence = {"start_cwd": entry.get("start_cwd"), "test_count": verification.test_count(command, text)}
        for key in ("test_files_start", "test_files_end"):
            if key in entry:
                evidence[key] = entry[key]
    outcome = transcript.complete(entry, text, code, errors, restarted, secs, cwd_after, owner, evidence=evidence)
    project = (extra or {}).get("project")
    reported = None
    if prepare is None and managed_jobs.ARTIFACT_MARKER in text:
        start_folder = cwd or entry.get("start_cwd") or sess.cwd
        reported = managed_jobs.JobOutput(start_folder, project or start_folder)
        for line in text.splitlines():
            if line.startswith(managed_jobs.ARTIFACT_MARKER):
                reported.feed(line, final=True)
        if project and not outcome["failed"] and reported.artifacts:
            jid = entry["id"]
            with lock:
                jobs[jid] = {"id": jid, "command": command, "cwd": start_folder, "proc": None,
                             "exit": code, "log": None, "started": t0, "entry": entry, "owner": owner,
                             "branch": (extra or {}).get("branch"), "reported": reported}
    files_made = {path: True for path in seen}
    for path in reported.artifacts if reported else ():
        try:
            if os.path.isfile(path) and os.path.getmtime(path) >= t0 - 1:
                files_made.setdefault(path, path.lower().endswith((".html", ".htm")))
        except OSError:
            continue
    cards = [card for path, previewed in files_made.items()
             if (card := artifacts.record(path, preview=previewed, private=outbound.holds_private()))]
    if cards:
        outcome["files"] = cards
    log(f"ran {entry['id']}: exit {code}, {errors} error(s), {secs:.1f} s{' (restarted)' if restarted else ''}")
    display = result_text(text, outcome, MAX_OUTPUT, compact=owner is not None, preview=preview)
    result = model_result(display, text, outcome, preview=preview) if owner is not None else display
    return result, outcome["failed"], outcome


# ---------------------------------------------------------------- HTTP
class ExclusiveServer(ThreadingHTTPServer):
    """No port sharing: on Windows SO_REUSEADDR would let a second program bind the same port and take requests."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _host_ok(self):
        return self.headers.get("Host") in HOSTS

    def _page(self):
        return self._host_ok() and self.headers.get("Origin") in PAGE_ORIGINS

    def _tool(self):
        return self._host_ok() and secrets.compare_digest(self.headers.get("X-Shell-Token") or "", TOKEN)

    def _reply(self, code, body=None):
        data = json.dumps(body if body is not None else {}).encode()
        return self._reply_bytes(code, data, "application/json")

    def _reply_bytes(self, code, data, content_type, download=None, policy=None):
        self.send_response(code)
        origin = self.headers.get("Origin")
        if origin in PAGE_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        if policy:
            self.send_header("Content-Security-Policy", policy)
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        try:
            cap = (36 << 20) if self.path.startswith(("/integrations/skill/install", "/chats/put", "/replies/start", "/agent/send")) and self._page() else (1 << 20)   # skill zips, pictures
            return json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), cap)) or b"{}")
        except ValueError:
            return None

    def do_OPTIONS(self):
        self._reply(204 if self._page() else 403)

    def _agent(self, method, u, body=None):
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        try:
            code, out = agent.handle(method, u.path, parse_qs(u.query), body or {})
        except Exception as e:      # noqa: BLE001 - one bad request must not take the terminal down
            log(f"agent error on {u.path}: {e!r}")
            code, out = 500, {"error": str(e)}
        return self._reply(code, out)

    def _frontier(self, method, u, body=None):
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        q = parse_qs(u.query)
        try:
            code, out = frontier.handle(method, u.path, lambda k: (q.get(k) or [""])[0], body or {}, agent.pdir)
        except Exception as e:      # noqa: BLE001
            log(f"frontier error on {u.path}: {e!r}")
            code, out = 500, {"error": str(e)}
        return self._reply(code, out)

    def _integrations(self, method, u, body=None):
        """The Integrations panel (connectors and skills): integrations.py."""
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        q = parse_qs(u.query)
        try:
            import importlib
            import integrations
            m = os.path.getmtime(integrations.__file__)
            if getattr(integrations, "_loaded_mtime", m) != m:      # edited on disk: use the new copy
                integrations = importlib.reload(integrations)
            integrations._loaded_mtime = m
            code, out = integrations.handle(method, u.path, lambda k: (q.get(k) or [""])[0], body or {})
        except Exception as e:      # noqa: BLE001
            log(f"integrations error on {u.path}: {e!r}")
            code, out = 500, {"error": str(e)}
        return self._reply(code, out)

    def _module(self, name, method, u, body=None):
        """Page-only endpoints served by a module in this folder (remote, chats), reloaded when its file changes."""
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        q = parse_qs(u.query)
        try:
            import importlib
            mod = importlib.import_module(name)
            m = os.path.getmtime(mod.__file__)
            if getattr(mod, "_loaded_mtime", m) != m:
                mod = importlib.reload(mod)
            mod._loaded_mtime = m
            code, out = mod.handle(method, u.path, lambda k: (q.get(k) or [""])[0], body or {})
        except Exception as e:      # noqa: BLE001
            log(f"{name} error on {u.path}: {e!r}")
            code, out = 500, {"error": str(e)}
        return self._reply(code, out)

    def _notify(self, method, u, body=None, mod=notify):
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        q = parse_qs(u.query)
        try:
            code, out = mod.handle(method, u.path, lambda k: (q.get(k) or [""])[0], body or {})
        except Exception as e:      # noqa: BLE001
            log(f"{mod.__name__} error on {u.path}: {e!r}")
            code, out = 500, {"error": str(e)}
        return self._reply(code, out)

    def _turbo(self, method):
        """The page's Turbo button: relayed to the model switcher, which runs <Alter>\\turbo\\turbo.py."""
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        req = urllib.request.Request(AP.SWITCHER_URL + "/api/turbo", method=method, data=b"{}" if method == "POST" else None,
                                     headers={"Content-Type": "application/json", "X-Strata-Switcher": "1"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return self._reply(200, json.loads(r.read()))
        except Exception as e:      # noqa: BLE001
            return self._reply(502, {"ok": False, "problems": [f"the model switcher did not answer: {e}"], "fixed": []})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/turbo/status":
            return self._turbo("GET")
        if u.path.startswith("/agent/"):
            return self._agent("GET", u)
        if u.path.startswith("/frontier/"):
            return self._frontier("GET", u)
        if u.path.startswith("/integrations/"):
            return self._integrations("GET", u)
        if u.path.startswith("/remote/"):
            return self._module("remote", "GET", u)
        if u.path.startswith("/notify/"):
            return self._notify("GET", u)
        if u.path.startswith("/computer/"):
            return self._notify("GET", u, mod=computer)
        if u.path.startswith("/brief/"):
            return self._notify("GET", u, mod=brief)
        if u.path.startswith("/lessons/"):
            return self._notify("GET", u, mod=learned)
        if u.path.startswith("/plan/"):
            return self._notify("GET", u, mod=jobplan)
        if u.path.startswith("/metrics/"):
            return self._notify("GET", u, mod=metrics)
        if u.path.startswith("/autoapprove/"):
            return self._notify("GET", u, mod=autoapprove)
        if u.path.startswith("/design/"):
            return self._notify("GET", u, mod=design)
        if u.path.startswith("/workfolder/"):
            return self._notify("GET", u, mod=workfolder)
        if u.path.startswith("/replies/"):
            return self._notify("GET", u, mod=replies)
        if u.path == "/artifacts/download":
            if not self._page():
                return self._reply(403, {"error": "not allowed"})
            found = artifacts.download((parse_qs(u.query).get("id") or [""])[0])
            if not found:
                return self._reply(404, {"error": "This file is no longer available."})
            data, name = found
            name = re.sub(r"[^a-zA-Z0-9._-]", "_", name)[:180]
            return self._reply_bytes(200, data, "application/octet-stream", name)
        if u.path.startswith("/pages/content/"):
            if not self._page() or not self.headers.get("X-Strata-Remote"):
                return self._reply(403, {"error": "not allowed"})
            found = pages.content(u.path[len("/pages/content"):], remote=True)
            if not found:
                return self._reply(404, {"error": "This preview file is unavailable."})
            data, kind, policy = found
            return self._reply_bytes(200, data, kind, policy=policy)
        if u.path.startswith("/pages/"):
            return self._notify("GET", u, mod=pages)
        if u.path.startswith("/chats/"):
            return self._module("chats", "GET", u)
        if u.path == "/health" and self._host_ok():
            return self._reply(200, {"ok": True, "pid": os.getpid(), "host_revision": HOST_REVISION,
                                     "code_context_budget": True, "managed_project_jobs": True, "staged_verification": True, "browser_sources": True,
                                     "chapter_export": True, "chapter_renderer_ready": bool(chapters.quarto_path())})
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        if u.path == "/pending":
            with lock:
                items = [{"id": k, "command": v["command"], "cwd": v["cwd"], "description": v["description"],
                          "background": v["background"], "require_approval": bool(v.get("require_approval")), "age_s": round(time.time() - v["created"]),
                          "kind": v.get("kind", "command"), "diff": v.get("diff"), "path": v.get("path"),
                          "session": v.get("session"), "agent": v.get("agent"), "advice": v.get("advice"), "goal": v.get("goal"), "steps": v.get("steps"), "app": v.get("app"), "by": v.get("by")}
                         for k, v in pending.items() if v["decision"] is None]
            return self._reply(200, {"pending": items, "timeout_s": APPROVAL_TIMEOUT_S})
        if u.path == "/terminal":
            qs = parse_qs(u.query)
            since = int((qs.get("since") or ["0"])[0] or 0)
            d = transcript.since(since, full=qs.get("full") == ["1"])
            # The folder the header shows is where commands actually run: the project Code mode works in, so it
            # matches the entries and the run bar. The host's own session (which starts in the home folder) is
            # only the fallback; showing its path would mislead the person.
            shown = None
            try:
                proj = next((r["root"] for r in agent.recent() if os.path.isdir(r.get("root", ""))), None)
                if proj:
                    shown = agent.terminals[proj].cwd if proj in agent.terminals else proj
            except Exception:      # noqa: BLE001
                shown = None
            d.update(cwd=shown or session.cwd, started=session.started,
                     jobs=[{"id": j["id"], "running": j["proc"].poll() is None}
                           for j in list(jobs.values()) if j["proc"] is not None])
            return self._reply(200, d)
        if u.path == "/terminal/output":
            run_id = (parse_qs(u.query).get("run") or [""])[0]
            output = transcript.read(run_id)
            if output is None:
                return self._reply(404, {"error": "This transcript is no longer in Terminal history."})
            return self._reply(200, {"output": output})
        return self._reply(404, {"error": "not found"})

    def _chapter(self):
        if not self._page():
            return self._reply(403, {"error": "not allowed"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._reply(400, {"error": "invalid request length"})
        if not 0 < length <= chapters.MAX_BODY:
            return self._reply(413, {"error": "The chapter request is empty or too large."})
        try:
            body = json.loads(self.rfile.read(length))
        except (UnicodeError, ValueError):
            return self._reply(400, {"error": "bad json"})
        try:
            data = chapters.export(body)
        except chapters.ExportError as error:
            return self._reply(error.status, {"error": str(error)})
        except (OSError, ValueError):
            log("chapter export could not read or write its temporary files")
            return self._reply(500, {"error": "Alter could not complete the chapter export. Try again."})
        kind = body["format"]
        title = body.get("title")
        download = chapters.filename(title if isinstance(title, str) else "", kind) if kind in ("docx", "pdf") else None
        return self._reply_bytes(200, data, chapters.FORMATS[kind], download)

    def do_POST(self):
        u = urlparse(self.path)
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._reply(403, {"error": "not allowed"})
        if u.path == "/chapters/export":
            return self._chapter()
        body = self._body()
        if body is None:
            return self._reply(400, {"error": "bad json"})
        if u.path == "/chat-markdown":
            return self._notify("POST", u, body, mod=chat_markdown)
        if u.path == "/artifacts/preview":
            if not self._page():
                return self._reply(403, {"error": "not allowed"})
            item = artifacts.lookup(body.get("id")) if isinstance(body, dict) else None
            if not item or not item["preview"]:
                return self._reply(404, {"error": "This preview file is no longer available."})
            try:
                page = pages.show(item["path"], item["title"], private=item["private"])
            except (ValueError, OSError):
                return self._reply(404, {"error": "This preview file is no longer available."})
            return self._reply(200, {"id": page["id"]})
        if u.path.startswith("/agent/"):
            return self._agent("POST", u, body)
        if u.path.startswith("/frontier/"):
            return self._frontier("POST", u, body)
        if u.path.startswith("/integrations/"):
            return self._integrations("POST", u, body)
        if u.path.startswith("/remote/"):
            return self._module("remote", "POST", u, body)
        if u.path.startswith("/notify/"):
            return self._notify("POST", u, body)
        if u.path.startswith("/computer/"):
            return self._notify("POST", u, body, mod=computer)
        if u.path.startswith("/brief/"):
            return self._notify("POST", u, body, mod=brief)
        if u.path.startswith("/lessons/"):
            return self._notify("POST", u, body, mod=learned)
        if u.path.startswith("/plan/"):
            return self._notify("POST", u, body, mod=jobplan)
        if u.path == "/metrics/review":
            return self._notify("POST", u, body, mod=metrics)
        if u.path.startswith("/autoapprove/"):
            return self._notify("POST", u, body, mod=autoapprove)
        if u.path.startswith("/design/"):
            return self._notify("POST", u, body, mod=design)
        if u.path.startswith("/workfolder/"):
            return self._notify("POST", u, body, mod=workfolder)
        if u.path.startswith("/replies/"):
            return self._notify("POST", u, body, mod=replies)
        if u.path == "/clientlog":                       # a page's script errors (phones have no console to read)
            if not self._page():
                return self._reply(403, {"error": "not allowed"})
            log("page report: " + json.dumps(body)[:2000])
            return self._reply(200, {"ok": True})
        if u.path.startswith("/chats/"):
            return self._module("chats", "POST", u, body)
        if u.path == "/turbo/repair":
            return self._turbo("POST")
        if u.path == "/termrun":                      # a command the person typed in the Terminal panel, run like one Qwen ran
            if not self._page():
                return self._reply(403, {"error": "not allowed"})
            command = str(body.get("command") or "").strip()
            if not command:
                return self._reply(400, {"error": "no command"})
            if len(command) > 8000:
                return self._reply(400, {"error": "that command is too long"})
            # Where it runs: Code mode's own terminal for the project, so a typed command lands where the code
            # is and shares its variables. The working folder the page picked wins over that; the host's own
            # terminal (which starts in the home folder) is the last resort.
            top = workfolder.get()
            if top and not os.path.isdir(top):
                top = None
            try:
                proj = next((r["root"] for r in agent.recent() if os.path.isdir(r.get("root", ""))), None)
            except Exception:      # noqa: BLE001
                proj = None
            sess = None
            if proj and agent.terminals.get(proj):
                sess = agent.terminals[proj]             # the project's PowerShell, already in F:\…
            elif top:
                sess = session
            elif proj:
                sess = agent.terminal(proj)              # Code mode's terminal for that project
            else:
                sess = session
            if sess is session and top:
                session.go_to = top                      # move the host's terminal there before the command
            entry = transcript.add(id=uuid.uuid4().hex[:12], kind="run", command=command, cwd=sess.cwd,
                                   status="running", output="")
            def worker():
                t0 = time.time()
                try:
                    out, code, errs, restarted, cwd = sess.run(command, 120, entry)
                    transcript.complete(entry, out, code, errs, restarted, time.time() - t0, cwd)
                except Exception as e:      # noqa: BLE001
                    transcript.update(entry, output=str(e), status="failed", exit=1, secs=round(time.time() - t0))
            threading.Thread(target=worker, daemon=True).start()
            return self._reply(200, {"ok": True, "id": entry["id"]})
        if u.path in ("/decide", "/reset"):
            if not self._page():
                return self._reply(403, {"error": "not allowed"})
            if u.path == "/reset":
                session.restart("the person clicked Restart in the Terminal panel")
                transcript.clear()             # the old runs go with the old PowerShell: nothing to show them
                transcript.add(id=uuid.uuid4().hex[:12], kind="note", command="", cwd=session.cwd, status="note",
                               output="Terminal restarted: earlier variables and settings are gone.")
                return self._reply(200, {"ok": True})
            decision = body.get("decision")
            if decision not in ("allow", "deny"):
                return self._reply(400, {"error": "decision must be allow or deny"})
            with lock:
                item = pending.get(body.get("id"))
                if not item or item["decision"] is not None:
                    return self._reply(404, {"error": "no such request"})
                item["decision"] = decision
                item["event"].set()
            log(f"{decision} {body.get('id')} by a click in the chat page ({self.headers.get('Origin')})")
            return self._reply(200, {"ok": True})
        if not self._tool():
            return self._reply(403, {"error": "not allowed"})
        global last_used
        last_used = time.time()
        began = time.perf_counter()
        rid = metrics.sole("chat")

        def done(name, text, err):                                    # what the chat's tools did, for the Analytics panel
            metrics.event(rid, "tool", name, secs=time.perf_counter() - began, ok=not err, result=metrics.result_of(text))
        if u.path == "/run":
            with metrics.attributed(rid):
                text, err, outcome = run_tool_with_outcome(body.get("arguments") or {}, body.get("call_id"))
            replies.add_files(rid, (outcome or {}).get("files", []))
            jobplan.saw("run_command", text, err)
            done("run_command", text, err)
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/computer-tool":                   # the chat's use_browser, use_apps and computer_result
            heard = computer.said["text"] if time.time() - computer.said["at"] < 3600 else ""
            with metrics.attributed(rid):
                text, err, _ = computer.tool(body.get("name"), body.get("arguments") or {}, "chat", f"chat {body.get('call_id')}", heard)
            jobplan.saw(body.get("name"), text, err)
            done(body.get("name"), text, err)
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/outbound":                        # asked by mcp_launch.py before every call of an online tool
            ok, text = outbound.check(body, lambda shown, why, cid: ask(shown, why, False, cid, extra={"kind": "outbound", "cwd": str(body.get("server") or "")}, key="outbound " + shown)[0])
            return self._reply(200, {"allow": ok, "text": text})
        if u.path == "/price-tool":                      # names of holdings are private too: the same lock as for a web search
            args = body.get("arguments") or {}
            ok, text = outbound.check({"server": "Yahoo Finance", "tool": "Price lookup", "arguments": {"symbols": args.get("symbols")}, "call_id": body.get("call_id")},
                                      lambda shown, why, cid: ask(shown, why, False, cid, extra={"kind": "outbound", "cwd": "Yahoo Finance"}, key="outbound " + shown)[0])
            text, err = prices.tool(args) if ok else (f"error: {text}", True)
            jobplan.saw("price_data", text, err)
            done("price_data", text, err)
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/pc-tool":                         # files, Windows settings and the morning brief
            text, err, _ = pc_tool(body.get("name"), body.get("arguments") or {}, "chat", body.get("call_id"))
            jobplan.saw(body.get("name"), text, err)
            done(body.get("name"), text, err)
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/report-tool":
            text, err = reports.tool(body.get("arguments") or {},
                                     on_file=lambda path: replies.add_files(rid, [artifacts.record(path)]))
            done("make_report", text, err)
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/page-tool":
            text, err = pages.tool(body.get("arguments") or {}, "chat", resolve=workfolder.resolve, private=outbound.holds_private(), key=f"chat {rid}", asked=replies.asked(rid),
                                   on_file=lambda page: replies.add_files(rid, [artifacts.record(
                                       page["path"], title=page["title"], preview=True, private=page["private"])]))
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/design-tool":
            text, err = design.guide(body.get("arguments") or {}, f"chat {rid}")
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/job/read":
            text, err = job_status(str(body.get("job_id") or ""), body.get("lines"))
            return self._reply(200, {"text": text, "isError": err})
        if u.path == "/job/stop":
            job = jobs.get(str(body.get("job_id") or ""))
            if not job or job["owner"] is not None or job["proc"] is None:
                return self._reply(200, {"text": "error: no such background job in this session", "isError": True})
            try:
                stop_background_job(job)
            except RuntimeError as error:
                return self._reply(200, {"text": str(error), "isError": True})
            return self._reply(200, {"text": f"{job['id']} is no longer running.", "isError": False})
        if u.path == "/cancel":
            computer.cancel(f"chat {body.get('call_id')}")
            with lock:
                aid = by_call.get(body.get("call_id"))
                if aid in pending and pending[aid]["decision"] is None:
                    pending[aid]["decision"] = "cancel"
                    pending[aid]["event"].set()
            return self._reply(200, {"ok": True})
        return self._reply(404, {"error": "not found"})


PC_TOOLS = ("find_files", "change_files", "pc_settings", "morning_brief", "read_long")


def pc_tool(name, args, by, call_id=None):
    """-> (text for the model, failed, whether private things were read)"""
    if name in ("find_files", "change_files"):
        return files.tool(name, args, by, call_id)
    if name == "job_plan":
        return (*jobplan.tool(args, by, call_id), False) if by == "chat" else ("error: the job plan is only for Chat", True, False)
    if name == "pc_settings":
        return pc_settings.tool(args, by, call_id)
    if name == "morning_brief":
        return brief.tool(args)
    if name == "read_long":
        return digest.tool(args, by, sys.modules[__name__], call_id)
    return f"error: no tool called {name}", True, False


def idle_watch():
    while True:
        time.sleep(60)
        busy = pending or computer.busy() or any(j["proc"].poll() is None for j in list(jobs.values()) if j["proc"] is not None) or session.run_lock.locked()
        if not busy and time.time() - last_used > IDLE_EXIT_S:
            log("idle for a long time: exiting")
            try:
                kill_tree(session.p.pid)
            except Exception:
                pass
            try:
                os.remove(TOKEN_FILE)
            except OSError:
                pass
            os._exit(0)


def main():
    global session
    try:
        server = ExclusiveServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        log(f"terminal host not started, port {PORT} busy: {e}")
        return 1
    session = Session()
    agent.init(sys.modules[__name__])
    frontier.init(log)
    computer.init(sys.modules[__name__])
    brief.init(sys.modules[__name__])
    learned.init(sys.modules[__name__])
    replies.init(sys.modules[__name__])
    files.init(sys.modules[__name__])
    jobplan.init(sys.modules[__name__])
    autoapprove.init(sys.modules[__name__])
    design.init(sys.modules[__name__])
    workfolder.init(sys.modules[__name__])
    metrics.ON = True                                                 # this is the real host: requests are recorded
    pc_settings.init(sys.modules[__name__])
    if not pages.serve():
        log(f"the page preview could not start: port {pages.PORT} is in use")
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(TOKEN)
    threading.Thread(target=idle_watch, daemon=True).start()
    threading.Thread(target=notify.watch, args=(lambda: pending, agent, log), daemon=True).start()
    log(f"terminal host listening on 127.0.0.1:{PORT} (pid {os.getpid()})")
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
