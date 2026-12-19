# Alter

**A local AI workstation built on [Strata](https://github.com/Niko1221/Strata).** Alter takes Strata's local model
server and chat page and adds what you need to work with it every day: a Claude-Code-style coding agent with a
persistent terminal, frontier models (Claude and others) that check and guide the local model only when it's worth
paying for, rich answers with charts, one-click integrations and skills, and private access from your phone or
another laptop.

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
| **Frontier supervision** | A frontier model as an adversarial reviewer (counterexamples, invalidating assumptions, falsification tests that Qwen then runs), called only when it's worth the money, in a compact message format: final checks, a correction loop, rescue when stuck, risk advice on commands, plans with acceptance tests. Lessons learned per project, a judge pool that routes easy, medium and hard work to cheaper or stronger models (OpenRouter, the Claude API, or the Claude CLI), and budgets per month, day and session |
| **Learning loop** | Every frontier correction is kept as a case. Fixes that recur become lessons, shared across projects, and retire when they stop helping. Past fixes are reused before paying again, the check gate learns from results, and the cases export as training data |
| **Fact checks** | Answers with prices, numbers, dates or medical, legal or financial claims are checked against the pages the model read; a badge lists each claim as verified, wrong, outdated or not in the sources |
| **Right sidebar** | Tasks, Terminal, Changes (git), Plan, System, Frontier, Instructions, Files, Preview (your running app), Integrations, Devices |
| **Integrations** | A catalog (GitHub, Notion, Brave Search, Context7, DeepWiki, Hugging Face, Playwright, folders, memory and more), your own MCP servers by address or command, and **skills** installed from a GitHub link, a zip or written in the panel. Keys go to Windows Credential Manager, never into a file |
| **Alter Remote** | Use Alter from your phone or laptop through [Tailscale](https://tailscale.com) (only your own devices; nothing public). Chats sync to the PC, a phone layout you can add to the Home Screen, and notifications when the model needs your OK or finishes |
| **Self-repair** | Alter checks every minute that its additions are still in place (after a Strata update, for example) and puts them back: the **⚡ Alter** button |
| **GPU safety** | A 2 GB VRAM reserve so the desktop and other apps keep working; no overclocking, power or driver changes |
| **Model switcher** | A small page (127.0.0.1:8090) to pick a model and context length, start, stop and switch |

Measured on a 6-task coding set with hidden tests (see [docs/EVALUATION.md](docs/EVALUATION.md)):

- **Qwen alone** solved 5 of 6 tasks for less than a cent of electricity.
- **Qwen with frontier checks** solved 6 of 6 for $0.10 a task. That is about 67% cheaper than Opus 5.5 doing the
  same work.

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
Model switcher :8090 (switcher/) ── starts models, runs the self-repair (turbo/) every minute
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

4. Open <http://127.0.0.1:8080>. Reload the model once from the switcher (<http://127.0.0.1:8090>), so it picks
   up Alter's tools.

Full guide, including frontier keys, integrations, phone access and troubleshooting: **[docs/SETUP.md](docs/SETUP.md)**.
Every feature in detail: **[docs/FEATURES.md](docs/FEATURES.md)**.

## Safety model

- **You approve every command and file change.** The page has no auto-approve, and nothing approves from a notification.
- **Frontier calls are opt-in per project, have budgets, and have secrets scrubbed.** What was sent is saved for you to
  read in the Frontier panel.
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
| `shell-tool/` | The host: terminal, Code mode (`agent.py`), frontier (`frontier.py`), integrations, chats, Remote, notifications, MCP servers |
| `ui-patch/` | The page add-ons and `apply_ui_patch.py` |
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
in `ui-patch/vendor/`.
