# Alter

**A local AI workstation built on [Strata](https://github.com/Niko1221/Strata).** Alter takes Strata's local model
server and chat page and adds what you need to work with it every day: a Claude-Code-style coding agent with a
persistent terminal, frontier models (Claude and others) that check and guide the local model only when it's worth
paying for (and that learn to need it less), rich answers with charts, one-click integrations and skills, and private
access from your phone or another laptop.

Your model, your files and your chats stay on your PC. A frontier model sees only what you allow, and every message
it is sent is logged for you to read.

> Status: a personal project, built and used daily on Windows 11 with an RTX 4070 SUPER (12 GB), a Ryzen 9 7950X and
> 64 GB RAM, running Qwen4-35B-A3B at 256K context, at about 95 tokens/s. Windows only for now.

---

## What Alter adds to Strata

| Area | What you get |
|---|---|
| **Rich answers** | Full markdown, tables with copy and CSV, Mermaid diagrams, KaTeX math, ECharts charts and stat cards from JSON, green and red numbers for gains and losses, syntax-highlighted code |
| **Web search** | Exa web search and page fetch for the chat (MCP), with sources |
| **Persistent terminal** | One PowerShell session that keeps its variables and folder, background jobs, and a **Run / Deny** card for every command. Nothing runs without your click |
| **Code mode** | A coding agent for a project folder or a git clone. Tools: list, read, search, edit and write files; run commands; to-do list; helpers that work in git worktrees. Modes: ask every time, accept edits, plan (read-only). Undo, diffs, a git panel, steering while it works, background sessions |
| **Frontier supervision** | A frontier model as an adversarial reviewer: it builds counterexamples, names assumptions that would break a change, and writes falsification tests that Qwen then runs for free. It is called only when a local estimate says it's worth the money, in a compact message format (reasoning effort per call type, replies that list only problems, only the relevant source passages sent, re-checks that send only what changed). Judge pool, budgets per month, day and session, and every call logged with exactly what was sent |
| **Providers and failover** | OpenRouter, the Claude API, the OpenAI API, the Gemini API, any OpenAI-compatible API (DeepSeek, xAI, Mistral, Groq...), and subscriptions through the Claude Code CLI and the Gemini CLI. They are used in your order: one that runs out of credit, refuses its key, hits a rate or plan limit or is down rests for a while, and the same request goes to the next one, with the same model family where it has one |
| **Learning loop** | Every frontier correction is kept as a case. Fixes that recur become lessons, shared across projects, and retire when they stop helping. Past fixes are reused before paying again, the check gate learns from results, and the cases export as training data |
| **Fact checks** | Answers with prices, numbers, dates or medical, legal or financial claims are checked against the pages the model read; a badge lists each claim as verified, wrong, outdated or not in the sources |
| **Right sidebar** | Tasks, Terminal, Changes (git), Plan, System, Frontier (in tabs: Overview, Providers, Judges, Learning, Activity, Settings), Instructions, Files, Preview (your running app), Integrations, Devices, Appearance, Chat settings |
| **Interface** | A redesigned header (brand mark, a status capsule that pulses while the model writes, Monitor and About in a More menu), a chat list you can resize by dragging and collapse with Ctrl+\\, and bundled fonts: Source Serif 4 for answers, Plus Jakarta Sans for the interface, JetBrains Mono for code. Switch between 8 fonts in Appearance; nothing loads from the internet |
| **Computer** | The local model opens and works your Windows apps, several in one task, through their named buttons and fields (native UI Automation, nothing to install). You approve every app, window and change. It also has its own browser, with an Accounts list that sets what it may do per site (money sites are read only), reads charts and drawings by sight, works out share trends from daily prices, makes checked Excel and Word files and a morning brief of your holdings and mail, sorts and finds files with undo, changes everyday Windows settings, and takes its tasks from the Chat or Code box; terminals, browsers, settings and password managers are never touched |
| **Lessons** | After a conversation or a failed task the local model looks back and may write down how to do better; you approve, or it is tested first. Only lessons that fit go with a message, and the store stays fast with a million of them. Text from websites and mails can never become a lesson |
| **Keeps going** | Replies run on the PC, so switching apps on the phone no longer ends them. A job that is not finished goes on by itself with another approach until it is done or needs you. Months of a group chat are collected and studied in one step |
| **Integrations** | A catalog (GitHub, Notion, Brave Search, Context7, DeepWiki, Hugging Face, Playwright, folders, memory and more), your own MCP servers by address or command, and **skills** installed from a GitHub link, a zip or written in the panel. Keys go to Windows Credential Manager, never into a file |
| **Alter Remote** | Use Alter from your phone or laptop through [Tailscale](https://tailscale.com) (only your own devices; nothing public). Chats sync to the PC, a phone layout you can add to the Home Screen, and notifications when the model needs your OK or finishes |
| **Self-repair** | Alter checks every minute that its additions are still in place (after a Strata update, for example) and puts them back: the **⚡ Alter** button |
| **GPU safety** | A 2 GB VRAM reserve so the desktop and other apps keep working; no overclocking, power or driver changes |
| **Model switcher** | A small page (127.0.0.1:8091) to pick a model and context length, start, stop and switch |

Measured on 6 hard coding tasks with hidden tests the agent never sees ([docs/EVALUATION.md](docs/EVALUATION.md)):

| Mode | Solved | Frontier spend per task | Same work on Opus |
|---|---|---|---|
| Qwen alone | 5–6 of 6 (varies between runs) | $0 (under 1¢ of electricity) | ~$0.33 |
| Qwen + frontier checks | **6 of 6** | **~$0.06** | ~$0.77 |
| Qwen + frontier plan first | **6 of 6** | ~$0.11 | ~$0.53 |

The adversarial judge and the compact message format cut frontier spend by 38% (checks) and 43% (plans) compared with
the first version, at the same results. The trade-off is time: a checked task takes about twice as long, because Qwen
also runs the judge's falsification tests.

## How it fits together

```
Browser (desktop, phone, laptop)
   │  http://127.0.0.1:8080   (or https://<your-pc>.<tailnet>.ts.net through Alter Remote)
   ▼
Strata server :8080 ── chat page + Alter add-ons (ui-patch/*.js, *.css)
   │   model (GPU) ── MCP tools: shell (terminal), skills, Exa, your integrations
   ▼
Alter host :8092 (shell-tool/terminal_host.py)
   terminal + approvals · Code mode agent · frontier supervision · integrations · chats · notifications
Model switcher :8091 (switcher/) ── starts models, runs the self-repair (turbo/) every minute
Alter Remote gateway :8095 (remote/) ── only behind `tailscale serve`, only for your Tailscale login
```

Everything listens on 127.0.0.1 only. The host answers only Strata's page; the tool servers need a secret token.

## Quick start

1. Install **Strata** (<https://github.com/Niko1221/Strata>), download a model and run it once.
2. Install **Python 3.10+** from python.org, and tick "Add to PATH".
3. Clone Alter and run the installer:

   ```powershell
   git clone https://github.com/<you>/Alter.git
   cd Alter
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

4. Open <http://127.0.0.1:8080>. Reload the model once from the switcher (<http://127.0.0.1:8091>), so it picks
   up Alter's tools.

Full guide, including frontier keys, integrations, phone access and troubleshooting: **[docs/SETUP.md](docs/SETUP.md)**.
Every feature in detail: **[docs/FEATURES.md](docs/FEATURES.md)**.

## Safety model

- **You approve commands and file changes by default.** Accept-edits mode, a project's always-allow list, an approved job plan and the **Auto-approve** switch (off until you turn it on) skip the card. Nothing approves from a notification.
- **Frontier calls are opt-in per project, have budgets, and have secrets scrubbed.** What was sent is saved for you to
  read in the Frontier panel. Budgets apply across every provider, including after a failover.
- **Subscription CLIs run read-only.** The Gemini CLI runs in plan mode (it cannot run tools) from an empty folder, so
  it never sees your files.
- **Keys stay in Windows Credential Manager.** The page can only ever see whether a key is set and its last 4
  characters.
- **Remote access is private.** It runs through Tailscale Serve (never Funnel), and the gateway accepts only the
  Tailscale logins in `remote/allowed.json`.
- **The machine is never pushed.** No overclocking, power-limit or driver changes, and a 2 GB VRAM reserve.

## Repository layout

| Folder | What it is |
|---|---|
| `alter_paths.py`, `alter.json` | Where Alter and Strata live. `alter.json` is per machine and git-ignored |
| `install.ps1`, `requirements-host.txt` | Setup |
| `shell-tool/` | The host: terminal, Code mode (`agent.py`), frontier (`frontier.py`, `providers.py`), integrations, chats, Remote, notifications, MCP servers |
| `ui-patch/` | The page add-ons, `apply_ui_patch.py`, and the bundled fonts (`fonts/`, `tools/fetch_fonts.py`) |
| `turbo/` | Self-repair (`turbo.py`) |
| `switcher/` | The model switcher and its sign-in task |
| `remote/` | The Alter Remote gateway and the home-screen app files |
| `integrations/` | The connector catalog. Your installed connectors and skills are git-ignored |
| `research/frontier-eval/` | The A/B evaluation harness and its coding tasks |
| `docs/` | Setup, features and evaluation |

Your data lives in git-ignored folders in the same place: `chats/`, `projects/`, `projects-data/`, the Remote keys,
the logs and the models.

## Credits and license

Alter is an add-on layer for **Strata** by Niko1221 (MIT). It does not include Strata's code; it adds files next to
Strata and changes Strata's page and configs at install time. Alter is released under the MIT license (see
[LICENSE](LICENSE)). Bundled third-party files: highlight.js (BSD-3), Mermaid (MIT) and Apache ECharts (Apache-2.0),
in `ui-patch/vendor/`; the fonts Source Serif 4, Newsreader, Lora, Plus Jakarta Sans, DM Sans, Inter, JetBrains Mono and
Fira Code (SIL Open Font License 1.1), in `ui-patch/fonts/`.
