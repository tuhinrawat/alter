Strata chat terminal (local add-on, not part of Strata)

terminal_host.py  The persistent terminal: ONE long-lived PowerShell. Folder, variables, functions, $env: settings and
                  loaded modules carry over between commands, like Claude Code's terminal. Background jobs run in their own
                  PowerShell with output logs in jobs\. Every command waits for your Run click in the chat.
                  Started by the model switcher (POST 127.0.0.1:8090/api/terminal), so it survives model switches.
                  Exits after 6 hours with nothing to do; starts again on the next command.
shell_mcp.py      The MCP server Strata starts (registered as "shell" in every run config). Tools: run_command,
                  read_output, stop_job. It forwards to the terminal host and asks the switcher to start it if needed.
shell-tool.log    Every request, every Run/Deny click, exit codes, restarts.

Approvals and the Terminal panel only answer the Strata page (Origin http://127.0.0.1:8080) on 127.0.0.1:8092; the tool
calls need the token in host.token. A command that runs past its time limit restarts the terminal (state lost) - long
tasks should use background: true.

In the chat: a Run / Deny bar above the message box for each command; a Terminal button opens the live panel
(Restart there gives a fresh PowerShell). Both are part of <Alter>\ui-patch (re-apply after strata update).
Turn the tools off for one chat: Chat settings > MCP tools.

Code mode (Phase 1)
agent.py         the coding agent: runs its own tool loop (up to 50 steps per message) against Strata's model,
                 sessions per project in <Alter>\projects-data\<id>\sessions, copies of edited files in ...\checkpoints
agent_tools.py   list / read / search files, exact-text edits and new files with diffs - all confined to the project folder
In the chat page: Chat | Code switch in the message bar; project picker (recent, browse, clone from GitHub into
<Alter>\projects); one persistent terminal per project; every command and file change waits for Run / Apply.
Project instructions: STRATA.md, CLAUDE.md or AGENTS.md in the project root.

Code mode (Phase 2)
Modes per session: Ask every time / Accept edits (commands still ask) / Plan (read-only, then "Carry it out").
Undo: on every file change, and "Undo all" for the session (refuses, unless confirmed, if you edited the file since).
Always allow: per project, exact commands, in <Alter>\projects-data\<id>\always-allow.json (edit or delete to revoke).
Git panel: changed files, diffs, commit all, create branch, discard a file (with confirmation). No push.
Long sessions are summarised at ~70% of the context. Messages sent while it works are read before its next step.
Guardrails: a file must be read before it is edited, and read again if it changed since.

Code mode (Phase 3)
Helpers (delegate tool): explore (read-only search), plan (read-only design), worker (makes changes in its own git
worktree, <Alter>\projects-data\<id>\worktrees\<name>, branch strata/<name>, from the last commit). Each has a fresh
context; only its report returns. They run one after another (one GPU). A worker's approvals show "worker helper".
Git panel > Worker branches: Diff, Review with Claude, Merge (commits the worker's changes and merges into your branch;
a conflicting merge is undone), Discard.
Background sessions: several sessions can work at once (they take turns on the model); a dot marks running ones and a
note appears when one finishes.
Review with Claude: buttons in the Git panel, on worker branches and on a plan. Runs `claude -p` with no tools, with your
own Claude login (ANTHROPIC_* variables removed), only when you click; it sends the diff or plan to Anthropic.

Frontier foundation (M2)
frontier.py       the only way out to a frontier model: level / project opt-in / budget checks, secret removal, the sent
                  log (<Alter>\projects-data\frontier\sent\<id>.json), the spend ledger (...\frontier\ledger.jsonl), and the
                  providers: OpenRouter (no-data-collection routing on), Claude API (official SDK in pylib\), Claude plan (CLI).
frontier_keys.py  keys in Windows Credential Manager as "Strata/frontier/openrouter" and "Strata/frontier/anthropic".
Defaults: level Light, budgets $20 / month, $5 / day, $1 / session; projects are blocked until you allow them.
Settings: <Alter>\projects-data\frontier\settings.json (the Frontier panel edits it).

Final check and correction loop (M3)
When a Code mode run changes files and the level is Light or Full, the project is allowed and a provider is ready, a
"Final check" bar appears at the top of the run. After Qwen finishes, Strata packs the evidence (request, diffs of the
files changed in this run, the last test run and whether it came after the last edit, Qwen's summary, project rules), sends
it to the judge model and reads a JSON verdict. Real issues (bug, test gap, risk; not style) go back to Qwen; it fixes them
or answers "DISAGREE #n: reason"; then a re-check. At most 2 rounds. Disputed or still-open points wait for your
Apply fix / Keep as is. The ◍ Check button checks a finished session on request. Each bar links to exactly what was sent.

When to ask (M4) - all decided locally, logged in <Alter>\projects-data\frontier\decisions.jsonl
Triage at the start of each run (easy/medium/hard, low/high risk) from the request and the project.
Final check only if worth it: always for sensitive files or risky requests; skipped for tiny changes whose tests passed after
the last edit; otherwise an estimated chance of a mistake (untested, failing tests, size, difficulty) against a bar that
rises when 70% of the month's budget is spent.
Help when stuck (Light and Full, at most 2 per run): same error 3 times, tests failing 3 times, same tool call 3 times,
3 broken tool calls, or 8 steps without progress -> the judge model sends Qwen a diagnosis and a hint.
Risk advice (Full): risky commands (recursive deletes, git push/reset --hard, piping downloads into a shell, installs,
deploys...) and edits to sensitive files or very large edits get go/caution/stop advice from the checker model, shown in
the approval; a "stop" makes even Accept-edits mode ask. Risky commands are never auto-run by Always allow.

Plan and acceptance tests (M5)
On Full for hard or high-risk tasks, or on any level but Off when you press "◍ Plan first" before sending: a local Explore
helper gathers context (free), the judge model writes a plan plus acceptance tests in NEW test files (never overwriting),
you approve the files (automatic in Accept edits; listed but not written in Plan mode), and Qwen works until they pass.
Strata tracks the tests' pass/fail from Qwen's test runs and notes if Qwen edits them; the final check is told both.
The plan shows in its own bar and in the sidebar's Plan panel.

Judge pool (after M6)
Several judges per provider, each allowed for easy / medium / hard tasks (Frontier panel > Judges). Default pool:
Sonnet 5.5 (easy, medium), Opus 5.5 (medium, hard), Fable 5.2 (hard). "Learn from results" picks, per task difficulty,
the judge with the best value so far: issues it raised that Qwen fixed or you applied count for it, issues you kept as
they were count against it, passes count a little, cost per call is subtracted; about 1 call in 8 tries a judge with
fewer than 5 results. With no data: cheapest for easy, strongest for hard and plans. Records: frontier\judging.jsonl.
Tuned 2026-12-19 from the A/B eval: the final check is skipped for easy tasks whose tests passed after the last edit when
the change is at most 80 lines of non-test code (tests Qwen adds do not count toward size). Still checked: untested or
failing, larger changes, sensitive files or requests, and medium or hard tasks.

Files and Preview panels (M7): /agent/tree and /agent/file read the open project (inside it only); /agent/previews finds
local addresses (localhost / 127.0.0.1) printed by running background jobs. The Preview frame can only load local
addresses (Strata's page header, kept by Turbo, allows nothing else).

Chat fact checks (M8)
When a Chat mode reply with checkable claims (prices, percentages, amounts, dates, medical / legal / financial statements)
finishes, its question, answer and the web results Qwen read go to a judge from the pool (frontier.factcheck), which marks
each claim supported / wrong / outdated / not in the sources, and notes when sources disagree. A badge under the reply
opens to every claim, with "Ask Qwen to correct it" when something is wrong. Automatic on Light and Full when "Fact-check
chat answers" is on (Frontier panel); a button on On demand; never on Off. Day and month budgets apply.
Results: <Alter>\projects-data\frontier\factchecks\.
