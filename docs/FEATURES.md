# Alter features

Everything Alter adds to Strata, and how each piece works.

## Chat answers

- **Markdown:** headings, nested and numbered lists, task lists, aligned tables with **Copy table** and **Copy CSV**,
  callouts (`> [!NOTE]`, `[!WARNING]` ...), strikethrough, links, and **Copy formatted** for a whole answer.
- **Diagrams and math:** Mermaid diagrams and KaTeX formulas, rendered in the answer.
- **Charts and stat cards:** a ` ```chart ` block (ECharts JSON) or ` ```stats ` block becomes an interactive chart or
  a row of cards. The model is told the formats, so prices and trends come out as visuals.
- **Gains and losses:** numbers like `+2.5%` and `−$3.20` turn green or red.
- **Live hints:** while an answer streams, the model's tool calls (web search, terminal, skills) show as compact cards.

## Web search

Exa's MCP server (`web_search_exa`, `web_fetch_exa`) is added to every model config, and the chat is told it has
the web. Answers cite the pages they used.

## Terminal

- One **persistent PowerShell** session for the chat. Variables, the current folder and loaded modules last between
  commands and through model switches, because the terminal host runs outside Strata.
- **Background jobs:** long commands (dev servers, builds) run in the background; the model reads their output and can
  stop them.
- **Run / Deny:** every command waits for your click and shows the model's reason. In Code mode, a cheap frontier
  "risk check" can add advice ("looks fine", "be careful", "advises against").
- **Terminal panel:** the full transcript, the folder, the running jobs, and Restart.

## Code mode

Switch the message box from Chat to **Code** and pick a project: a folder, or a git clone into `projects/`.

- **Tools:** `list_files`, `read_file`, `search_files` (ripgrep), `edit_file` (exact-text replace, shown as a diff),
  `write_file`, `run_command`, `read_output`, `stop_job`, `update_todos`, `delegate` (helpers).
- **Modes:** *Ask every time* (approve each edit and command), *Accept edits* (file edits apply; commands still ask),
  *Plan* (read-only).
- **Safety:** edits only inside the project; a file must be read before it is edited; **Undo** for every change;
  "always allow" for commands you trust per project (for example the test command).
- **Helpers:** explore, plan and worker helpers. Workers run in their own **git worktrees**, so parallel work does not
  collide.
- **Steering:** send a message while it works and it reads it at the next step. Stop any time.
- **Background sessions:** several sessions per project; the Tasks panel shows them all.
- **Long sessions** are summarised automatically, so they do not overflow the context.
- **Git panel:** status, diff, stage, commit and branch, from the sidebar.

## Frontier supervision

A frontier model (via OpenRouter, the Claude API, or the Claude CLI) reviews the local model's work, but only where it
pays off:

| Moment | What happens |
|---|---|
| **Triage** | Each task is rated easy, medium or hard and low or high risk (by the local model, free) |
| **Plan first** | On hard or risky tasks (Full level), or when you click: a plan plus acceptance tests the local model must pass |
| **Final check** | When the predicted chance of a mistake is high enough: the diff, tests and request go to a judge, who returns issues by severity |
| **Correction loop** | Issues go back to the local model, then a re-check (bounded rounds) |
| **Rescue** | When tests keep failing, a hint for the next step |
| **Risk advice** | A cheap check on commands before you approve them |
| **Lessons** | Fixed issues become short rules for that project, active once seen twice, and added to the local model's prompt |

- **Judge pool:** several models with roles (easy and medium, medium and hard, hard). Routing can learn from which
  judge found real problems.
- **Worth-it rule:** a check runs only when its expected value is above its cost (changed lines, files, tests run
  or not, difficulty).
- **Budgets:** month, day and session. A request that would pass a cap is refused. A ledger records every call
  with its tokens and cost.
- **Transparency:** what was sent is saved and viewable, with secrets scrubbed first (keys, tokens, `.env` values).
- **Per-project permission:** nothing from a project leaves the PC until you allow that project.
- **Metrics:** the Frontier panel shows calls, cost and what the checks found.

### Fact checks (chat)

When a chat answer contains checkable claims (prices, percentages, amounts, dates, or medical, legal or financial
statements), the question, the answer and the pages the model read go to a judge. Each claim comes back as supported,
contradicted, outdated or not in the sources, with notes where sources disagree. The badge under the answer opens to
every claim. **Ask the model to correct it** sends the problems back as a follow-up.

## Sidebar panels

Tasks · Terminal · Changes (git) · Plan · System (GPU, memory, context) · Frontier · Instructions (per-project rules)
· Files (a read-only tree and viewer; step cards link to files) · Preview (your local dev server in a sandboxed frame,
found automatically from job output) · Integrations · Devices.

## Integrations and skills

- **Catalog:** Context7, DeepWiki, Hugging Face, GitHub, Notion, Brave Search, folders on this PC, a memory graph,
  Playwright, step-by-step thinking. Each shows what it can access and what it sends before you add it.
- **Your own:** any MCP server by URL (Streamable HTTP) or by command (for example `npx -y some-server`).
- **Keys** go to Windows Credential Manager. Strata's config only holds `python mcp_launch.py <id>`, which adds the key
  when it starts the server: as an environment variable for local servers, or a header through a small bridge for
  remote ones.
- **Live status** for each connector: Ready (N tools), Did not start (with the reason), Waiting for reload.
  **Test** starts it and lists its tools without touching the running model.
- **Skills:** folders with a `SKILL.md`. Install them from a GitHub repository or subfolder, a zip, or write one. The
  `skills` tool server lists one line per enabled skill, and the model calls `read_skill` before a matching task.
  Scripts inside a skill never run by themselves.

## Alter Remote

- **Private access** through Tailscale Serve: HTTPS with a real certificate, only on your tailnet, never Funnel.
- **The gateway** (`remote/gateway.py`) checks the Tailscale login on every request against `remote/allowed.json`, then
  passes it on as if it came from the PC. Strata, the host and the switcher stay on 127.0.0.1.
- **One conversation everywhere:** chats are stored on the PC (`chats/`) and merged with each browser's copy (newest
  wins, deletes sync). Changes from another device appear within a few seconds.
- **Phone layout:**
  - a ☰ chat drawer;
  - a ⋯ sheet with every panel, Monitor, About and Unload;
  - side panels open full screen;
  - a one-row message box (+ menu, auto-growing text, round send) with a Chat / Code switch;
  - a swipeable Code project bar;
  - large Run / Deny buttons;
  - safe areas for notched phones.
- **Home-screen app:** a manifest, icons, and an offline page ("Can't reach your PC").
- **Notifications:** "the model needs your OK", "a Code task finished or failed", "a long answer is ready".
  - Open pages show them while in the background.
  - Subscribed devices get **Web Push** even with the app closed. It is encrypted end-to-end to the device (RFC 8291,
    VAPID), and sent only to known push services.
  - A notification never approves anything.

## Self-repair (the ⚡ Alter button)

`turbo/turbo.py` runs every minute from the switcher and on a click:

- the page add-ons are installed and current in every Strata Control version;
- every model config has the terminal, skills, web search and enabled integrations, the tool time limit, and the
  VRAM reserve;
- the page may frame local previews (one line in Strata's server; the original is kept);
- the host and, when Remote is on, the gateway are running.

It repairs anything missing and logs to `turbo/turbo.log`. The button is green when all is well, and amber
("Back to Alter") when something needs a repair.

## Model switcher

<http://127.0.0.1:8090>: installed models with notes, context choices (32K to 1M where the model supports it), start,
stop and switch with live progress, and GPU, RAM and commit status. It starts at sign-in, starts the host, and runs
the self-repair.

## Evaluation tools

`research/frontier-eval/run_ab.py` runs Code mode on tasks with hidden tests in three conditions (local only, local + checks,
local + plan) and reports pass rates, time, steps and frontier cost. `research/frontier-eval/tools/savings.py` prices the local
model's real token use at frontier API rates. Results: [EVALUATION.md](EVALUATION.md).
