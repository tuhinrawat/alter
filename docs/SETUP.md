# Setting up Alter

This guide takes you from nothing to Alter running on your PC, then adds a frontier model, integrations and your phone.
It takes about 15 minutes, plus model download time.

## 1. What you need

| | Minimum | Tested with |
|---|---|---|
| OS | Windows 10/11, 64-bit | Windows 11 Pro |
| GPU | Anything Strata supports; 8 GB VRAM or more recommended | RTX 4070 SUPER 12 GB |
| RAM | 32 GB (64 GB for large MoE models) | 64 GB |
| Disk | Room for your models; an SSD helps a lot | NVMe |
| Software | Strata, Python 3.10+, git | Strata 0.1.84, Python 3.14 |
| Optional | Node.js (for npm-based integrations), Tailscale (phone and laptop access) | Node 24, Tailscale 1.106 |

## 2. Install Strata and a model

Follow Strata's own guide: <https://github.com/Niko1221/Strata>. Download a model and start it once, then make sure
<http://127.0.0.1:8080> shows Strata's chat page. Alter adds to that page; it does not replace Strata.

Note where Strata keeps its data (the folder with `terminal\current\bin\strata.cmd`, often your chosen install drive,
for example `D:\Strata`) and where your models are.

## 3. Install Alter

```powershell
git clone https://github.com/<you>/Alter.git
cd Alter
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

If Strata's data or models are not in the default place, tell the installer:

```powershell
.\install.ps1 -StrataData D:\Strata -ModelRoots D:\Strata\models, E:\models
```

The installer:

1. finds Strata and a Python with pip;
2. writes `alter.json` with this PC's paths (git-ignored; edit it later if you move things);
3. installs two optional libraries into `shell-tool\pylib`, built for the Python that runs the host;
4. adds the page add-ons to Strata's chat page, and Alter's tools (terminal, skills, web search) and settings to every
   Strata model config;
5. registers **Alter switcher** to start when you sign in, starts it, and opens Alter.

Then open the switcher at <http://127.0.0.1:8091> and start or switch to a model. A model that was already running gets
Alter's tools at its next load.

**Check it worked:** the chat header says **Alter**, there is a **⚡ Alter** button with a green dot, and a column of
icons on the right edge (the sidebar). Ask "run `Get-Date` in the terminal": a Run / Deny card should appear.

## 4. A frontier model (optional, recommended)

Open the **◍ Frontier** panel in the sidebar.

1. **Providers:** add every key or subscription you have. Alter uses them in your order and switches automatically
   when one is out of credit, refuses its key, hits a rate or plan limit, or is down; the failed one rests for a while.
   - API keys (billed per token): OpenRouter, the Claude API, the OpenAI API, the Gemini API (AI Studio key), or any
     OpenAI-compatible API such as DeepSeek, xAI, Mistral or Groq (give its address and prices).
   - Subscriptions (no key; the plan's limits apply): Claude Pro or Max through the Claude Code CLI (`claude auth login`),
     and a Google AI plan through the Gemini CLI (`npm install -g @google/gemini-cli`, then run `gemini` and sign in).
   A ChatGPT or Gemini app subscription is not an API key. Keys go to Windows Credential Manager.
2. **Level:**
   - *Off* - nothing is sent;
   - *On demand* - only when you click;
   - *Light* - final checks when worth it, plus help when stuck (recommended);
   - *Full* - also plans for hard or risky tasks.
3. **Budgets:** month, day and session caps. Calls stop when a cap is reached.
4. **Projects:** a project's code goes to a frontier model only if you allow that project.
5. **Judge pool:** pick which models handle easy, medium and hard work; "learn" routing adjusts from results.

Every call shows what was sent, the cost, and why it was made. Chat answers with checkable facts get a fact-check
badge when the level is Light or Full; this has its own switch in the panel.

## 5. Integrations and skills (optional)

Open **⊕ Integrations**:

- **Catalog:** pick one, read what it can access and what it sends, add a key if it needs one, then **Add and test**.
  Packages that come from npm need Node.js.
- **Your own:** any MCP server, by address (Streamable HTTP) or by the command that starts it.
- **Skills:** install from a GitHub link (a repository, or a folder with a `SKILL.md`), upload a zip, or write one.
  The model sees one line per skill and reads the rest only when a task needs it.

Click **Reload now** after changes. Strata reads its tools when a model loads.

## 6. Phone and laptop: Alter Remote (optional)

1. Install [Tailscale](https://tailscale.com/download) on the PC and sign in.
2. Install Tailscale on your phone or laptop and sign in with **the same account**.
3. In Alter, open **📱 Devices** and click **Turn on**. The first time, Tailscale asks for a one-time OK to turn on
   *Serve* and *HTTPS certificates* for your tailnet. Click **Approve in Tailscale**, approve, then click
   **I approved it: turn on**.
4. Open the address the panel shows (like `https://my-pc.tail1234.ts.net`) on the other device. On a phone, use
   **Add to Home Screen**. On iPhone, notifications only work from the home-screen app.
5. On the phone, open ⋯ → Devices → **Turn on notifications here**, then **Also notify me when the app is closed**.

Only devices signed in to your Tailscale account can reach it, and only the logins in `remote\allowed.json` get in.
Turning it off in the panel removes the Tailscale Serve setting.

## Ports

| Port | What | Reachable from |
|---|---|---|
| 8080 | Strata (chat page, OpenAI- and Anthropic-compatible API) | this PC |
| 8081 | PolyStrata page and API (when selected in Switcher) | this PC |
| 8091 | Model switcher (8090 is left free for NVIDIA NOCA's router) | this PC |
| 8092 | Alter host (terminal, agent, frontier, integrations, chats, notifications) | this PC (Strata's page only) |
| 8095 | Alter Remote gateway | this PC; published only to your tailnet by Tailscale Serve |

## Optional PolyStrata backend

[Install PolyStrata and verify switching on Windows](POLYSTRATA_SWITCHER.md).

## Updating

```powershell
cd Alter
git pull
python -I ui-patch\apply_ui_patch.py
```

The Switcher rechecks the installation every minute and can restore the page add-ons after a Strata update. Refresh the
page once after installing update verification. The header button shows **Update verified** when the tab and the running
terminal host match the installed builds. **Refresh Alter** means the tab needs a reload. **Restart terminal host** means
the host needs a restart after active work has finished. If both are stale, the button lists both actions. Clicking the
button checks again and repairs the existing setup issues. [Windows verification steps](EVALUATION.md#verify-an-alter-update-on-windows)

## Uninstalling

```powershell
python -I ui-patch\apply_ui_patch.py --undo          # Strata's page back to stock
.\switcher\install-autostart.ps1 -Remove             # no sign-in task
```

Then remove the `shell`, `skills` and integration entries from `mcp_servers` in
`%LOCALAPPDATA%\Strata\install\strata-*.json`, or reinstall Strata's configs. Delete the Alter folder last. It holds
your chats and project data, so copy anything you want to keep first.

## Troubleshooting

| Symptom | Look at |
|---|---|
| No sidebar icons and no ⚡ Alter button | Refresh the page; click ⚡; run `python -I ui-patch\apply_ui_patch.py --status` |
| "The terminal is not available" | `shell-tool\shell-tool.log`; is the switcher running (<http://127.0.0.1:8091>)? |
| A new integration does not appear | Integrations → Reload now; then Connected shows "Ready" or "Did not start" with the reason |
| The phone shows "Can't reach your PC" | Is the PC on and awake? Is Tailscale on on both devices? Does Devices say Remote access is on? |
| Frontier calls do nothing | Frontier panel: level not Off, a provider key set, the project allowed, budget left |
| `remote\gateway.log`, `turbo\turbo.log`, `switcher\last-switch.log` | Logs for Remote, self-repair and model switches |
