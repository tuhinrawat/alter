# Alter features

Everything Alter adds to Strata, and how each piece works.

## Chat and Code replies

At the end of a finished Chat or Code reply, **Deliverables** groups the chapter and any created files.
Choose **Preview** to see the paginated view, or **PDF** or **Word** to download directly. Headings, tables, equations, and
code carry into both downloads. Rendered Mermaid diagrams and charts are embedded as figures. If a figure cannot render, its source stays visible. The exporter works
locally and previews the selected reply, so it does not need another model call. Install Quarto on the PC running Alter
before exporting a chapter. [Quarto for Windows](https://quarto.org/docs/get-started/)

Click the context meter in Chat or Code to see its breakdown. In Chat, the meter compares the estimated working text
against the model window and shows the separate summary trigger in the breakdown. Older messages remain visible after
they have been summarized for the model. The **Deliverables** section links the outputs Alter recorded during that reply.
Shell commands can register each deliverable by printing `ALTER_ARTIFACT: relative/path`.

- **Markdown:** headings, nested and numbered lists, task lists, aligned tables with **Copy table** and **Copy CSV**,
  callouts (`> [!NOTE]`, `[!WARNING]` ...), strikethrough, links, and **Copy formatted** for a whole answer.
- **Diagrams and math:** Mermaid diagrams and KaTeX formulas, rendered in the answer.
- **Charts and stat cards:** a ` ```chart ` block (ECharts JSON) or ` ```stats ` block becomes an interactive chart or
  a row of cards. The model is told the formats, so prices and trends come out as visuals.
- **Gains and losses:** numbers like `+2.5%` and `−$3.20` turn green or red.
- **Live activity:** expand **Activity** to see tool calls and their output while the answer streams. In Code, verification and project test runs stay visible alongside the reply.

## Model Visualiser

Open **Review & monitor → Model Visualiser** in Chat or Code, then send a message. Select a numbered model call
to see its prompt reuse bar, fresh and reused token counts, first output time and the model's reported prompt reading
and generation times. **Timing** shows events within that call. **Request events** includes status and frontier review
events from the full turn.

Enable **Capture payloads for new requests** before sending. **Messages** opens the latest user-role message and
groups instructions and earlier history. In Code, stamped project and saved task context are shown separately from the user text. **Tools** shows arguments, execution time, status and returned content,
including the model-facing version when available. **Response** renders the visible reply as Markdown. **Raw JSON**
offers an expandable field tree and indented JSON source in the captured message order. Capture is temporary and bounded, and omitted payloads are labeled.

**Memory** shows the latest overall system RAM and GPU VRAM sampled while the panel was open during the request.
**Active KV cache** shows placement from the running Strata launch's engine log when available.
Streaming logs can report a GPU-resident cell count and pinned RAM. Elastic logs can report GPU allocation
or a cell count. Parked conversation RAM, when provided by Strata's metrics, is listed separately. Drag the right panel’s left edge to resize it within the workspace. When the edge has keyboard focus, use the arrow keys to resize or End to use the maximum width.

## Web search

Chat and Code use Exa to search the public web and read pages. Answers can cite the pages they used. In Code, a web request
with terms beyond the user's request can bring up a **Send / Deny** card showing what will be sent to Exa.

## Browser sources

For an Alter browser task, **Computer → Browser sources** shows which pages were read. When Alter gathers the same fields from multiple page addresses, each verified value includes the source address and the text that supports it. Pages with the same title are distinguished by address. A page that could not be read is marked **Unread**.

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

- **Run & Test:** choose an existing Python `unittest` or Node `package.json` command, or enter your own. The dialog shows the exact command and project folder before the standard Run / Deny card. Foreground commands show their exit result in Code. Background jobs appear in Terminal and Tasks, with local preview URLs available when the app prints one.
- **Project jobs:** Tasks shows each background command's project, working folder, run status, log, and reported local preview. Open the preview or stop that job from its row. After refreshing Alter, Preview reconnects to the selected job while the terminal host and server are still running. Project commands can report a local build output by printing `ALTER_ARTIFACT: dist` (use the actual path inside the command's working folder).
- **Verification:** After a turn with file edits or test commands, Code shows counts for **Passed**, **Failed**, **Skipped**, and **Unconfirmed** results, followed by the individual checks and commands. The card stays visible when Activity is collapsed. Test rows show when the command ran relative to the last edit, its exit status, and any recorded reason or output. Denied commands and runs that found zero tests appear as **Skipped**. The local request review has its own status.
- **Changes after tests:** For the latest tracked pass in a Code session, Verification checks up to 12 files Alter edited in that task against the versions captured around the foreground test. The **Files** panel also shows changes to files from the project's latest tracked pass and names the Code session. **Open verification** jumps to that session's original card. **Re-run tests** uses the original command and project folder on an approval card. [Windows verification](EVALUATION.md#verify-changes-after-tests-on-windows)
- **Files panel search:** Search the selected Code project by file name or literal text. Open a result in the read-only viewer, or use **Add to Code prompt** to put its project-relative path and matching line into the draft.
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
- **Code scheduling pilot.** The most recently submitted Code session gets priority at the next model-call boundary, and older queued work gets a turn. Tasks shows when a session is waiting for Qwen. [Windows scheduling benchmark](EVALUATION.md#p03-code-inference-scheduling-on-windows)
- **Code memory guard pilot.** Background Code turns can wait for RAM or GPU memory to recover before getting a model slot. Tasks shows the memory reading behind the hold. [Windows memory guard benchmark](EVALUATION.md#p04-code-memory-backpressure-on-windows)
- **Long sessions.** As the context fills, Alter uses the recorded task state and short excerpts to summarize older turns. It keeps the current request and its tool results available in full.
- **Resuming Code work.** When you reopen a saved session and send a message, Alter gives the local model a short record of earlier requests, edits, test results, and actions whose outcomes are unknown. The Code session shows a note when it loads that record. Alter also includes this record after summarising older conversation context.
- **Interrupted Code tasks.** After a terminal host restart, an interrupted request shows its last recorded edit and any actions with an unknown outcome. **Resume task** asks Qwen to inspect the current project and continue the original request. Shell commands proposed during recovery each require approval. [Windows verification](EVALUATION.md#verify-interrupted-code-task-recovery-on-windows)
- **Changes panel:** inspect Git status and diffs, create a branch, and select files for **Review and commit**. The review shows the selected diff and whether those working files match a recorded passing test. **Commit selected files** records the reviewed Git tree. [Windows verification](EVALUATION.md#verify-review-and-commit-on-windows)
- **Test this commit:** in **Changes → Recent commits**, approve the project's latest recorded foreground test command against a temporary checkout of an exact commit. Results appear beside the commit hash. [Windows verification](EVALUATION.md#verify-test-this-commit-on-windows)
- **Review push:** choose a configured Git remote and destination branch, then inspect the commits the destination branch would gain and each recorded commit test result. **Push** confirms the reviewed update to that branch. [Windows verification](EVALUATION.md#verify-review-push-on-windows)
- **Recent pushes:** expand an Alter push in **Changes** to see its destination, time, outcome, reviewed commits, and the commit test results recorded at the time. The history is saved per project and is available after restarting Alter.
- **Branch sync:** **Changes** compares the current branch with its configured upstream and shows commits ahead or behind. **Fetch** updates that remote-tracking ref and records the time without touching the checkout. [Windows verification](EVALUATION.md#verify-branch-sync-on-windows)
- **Upstream and incoming changes:** **Set upstream** connects the current branch to a remote branch. **Review incoming** shows the fetched commits, changed files and diff before you fast-forward or start a merge. Resolve conflicted files in Changes, run tests and commit the staged merge. [Windows verification](EVALUATION.md#verify-the-complete-changes-workflow-on-windows)
- **Draft pull request:** Review and edit the proposed title and description for two published branches in one GitHub.com repository. Alter includes the changed-file summary and recorded commit tests. **Create draft on GitHub** uses the signed-in GitHub CLI.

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

### A judge that challenges, not one that agrees

A judge that only grades Qwen's answer can give false confidence, so every review is adversarial:

1. **Derive first.** The judge works out the expected behaviour from the request before reading Qwen's summary.
2. **Check the conclusion.** Is "done and correct" actually true?
3. **Construct counterexamples.** Concrete inputs where the code fails. Only failing ones are reported.
4. **Name invalidating assumptions.** What would have to be false for the change to be wrong.
5. **Judge the evidence.** Are the tests and outputs sufficient?
6. **Write falsification tests.** Checks that would fail if the change were wrong, even when the review passes.

The falsification tests are what make a pass trustworthy. After a passing review, Qwen adds them to the project's tests
and runs them on this PC, for free. A pass only stands if they pass too; if one fails, Qwen fixes the code. Fact checks
challenge the same way: beyond each claim, the judge says whether the conclusion holds, which assumptions would break
it, a counterexample, and what evidence is missing.

### Compact messages

Output costs 5× input, and hidden reasoning counts as output, so the protocol cuts both:

- **Effort per call type.** Final checks and fact checks run at medium effort (high on hard tasks), re-checks at low,
  plans and rescues at high. You can change these in the settings.
- **Coded replies that list only problems.** A clean review can be just `{"v":"pass"}`. Issues, counterexamples and tests
  are short arrays, and supported claims come back as numbers only.
- **Number it locally, refer to it remotely.** Qwen numbers an answer's claims for free. Alter sends only the source
  passages that mention each claim, not whole pages: about 50% less input. Test files are sent as their names and
  assertions, diffs with one line of context, and re-checks only the changes since the last round.
- **One round where possible.** Fixes, counterexamples and falsification tests arrive in the same reply.
- **Measured:** a fact check fell from 4,956 in / 1,496 out ($0.025) to 3,902 in / 438 out ($0.012), while finding
  more problems.

### The learning loop

The goal: Qwen gets better with every correction, and Alter calls the frontier model less over time.

- **Cases.** Every intervention is kept with its outcome in `projects-data/frontier/cases.jsonl`: a check's issues, a
  rescue hint, a fact check's corrections. Outcomes are fixed, helped, held (falsification tests passed), disputed or
  not helpful. Secrets are scrubbed first.
- **Lessons from every source.** Fixed review issues, rescue hints that led to passing tests, and bugs caught by
  falsification tests become lesson candidates. A candidate turns active when the same kind of fix comes back.
  Vague lessons are rejected.
- **Shared lessons.** A lesson that turns up in a second project is promoted to every project.
- **Chat lessons.** Fact-check corrections become rules for chat answers (for example, "confirm live prices with two
  sources"). They're added to the chat's system note once they recur.
- **Retirement.** Each lesson counts its uses and how often its mistake came back anyway.
  - *Not working:* the mistake came back 3 times. Rephrase or delete the lesson.
  - *Learned:* used 30 times with no repeat in 90 days. It leaves the prompt, which keeps the prompt short as Alter grows.
- **Memory before money.** When Qwen is stuck, a past hint that helped on a similar problem is reused first, for free.
  Alter pays for a new hint only if Qwen stays stuck.
- **A gate that learns.** The "is a check worth it?" estimate blends with how often checks on that difficulty actually
  found something real.
- **Visible.** The Frontier panel's *Learning* section shows:
  - cases and their outcomes;
  - paid calls saved by memory;
  - frontier calls per task by week (should fall over time);
  - the gate's learned rates;
  - message sizes per call type;
  - shared and chat lessons, with on, off and delete.
- **Training-ready.** *Download training data* exports the cases as chat-format JSONL pairs (what Qwen did, and what
  fixed it), for fine-tuning a local model later.

### Fact checks (chat)

When a chat answer contains checkable claims (prices, percentages, amounts, dates, or medical, legal or financial
statements), the question, the answer and the pages the model read go to a judge. Each claim comes back as supported,
contradicted, outdated or not in the sources, with notes where sources disagree. The badge under the answer opens to
every claim. **Ask the model to correct it** sends the problems back as a follow-up.

## Docked navigation

On desktop, **Chat** and **Code** are always available in the header. In **Chat**, the left sidebar shows **New chat** and recent conversations. In **Code**, it shows the active project, its sessions, and shortcuts for **Files**, **Changes**, **Tasks**, **Terminal**, and **Preview**.

**Review & monitor** provides **Lessons**, **Analytics**, and **Frontier**. **Chat settings** and **All tools** provide the remaining controls. Tool panels open beside the conversation. On phones, use the **Panels and more** menu. [Windows verification](EVALUATION.md#verify-docked-navigation-on-windows)

## Computer (native Windows apps)

The **Computer** panel lets the local model work your Windows apps for you. Write the goal, pick the window to start in or let
the model choose, and press Start. One task can use several windows, for example Calculator and then a form.

- **Native:** Windows UI Automation through a small helper (`shell-tool/desktop/helper.ps1`). Nothing to install, no admin
  rights, no virtual machine. It uses named controls ("the Save button"), not screen positions, and does not move your mouse.
- **What it can do:** press buttons, tick boxes, choose options, fill in text, set sliders and other numbers, pick from
  drop-down lists and menus, and scroll.
- **Apps and windows need a yes once per task:** before the model opens an app, or reads a window you did not pick, a card names
  it. Until then it only knows the titles of open windows and the names of installed apps. If an app with document tabs comes up
  with one of your own documents in front, that document gets its own card.
- **Opening apps:** only from the Start menu's list, by name; never a path, a file or a command. Links, games, uninstallers,
  Windows' own tools and every app under "Never used" are left out.
- **You approve every change:** changes that belong together (a whole form, then Save) come on one card that lists each one
  exactly, up to 10. Scrolling only looks, so it does not ask. **Stop now** ends the task, also while a card is waiting or
  between two steps. Declining ends the task.
- **Approval is tied to the control:** if the control or its value has changed since the card was shown, nothing happens, so
  something you typed meanwhile is not overwritten.
- **Read back:** after each change the value is read from the app again. The first step that fails, or does not hold what was
  asked, ends the set. A plain button has nothing to read back, so it is never reported as checked.
- **No blind repeats:** nothing is retried by itself. If it is not known whether a step happened, the model must look again,
  and proposing the same step once more puts a warning on the card.
- **The right control:** the model gives each control's name as well as its number. If the two disagree, the name decides when only
  one control has it; otherwise nothing is done. Several buttons in a row stop as soon as the window shows other controls.
- **Never used:** terminals, code editors, browsers, File Explorer, Windows settings, the Store, remote control, password managers,
  disk, driver and overclocking tools, and Claude.
  Password fields are never read or filled.
- **One document:** in apps with document tabs (Notepad and similar) only the tab in front can be read; the others are
  not even listed. If you switch to another document while a card is waiting, that approval is void.
- **Checked part by part:** the goal is split into its separate parts before any result is seen. After the last step a fresh model
  call has to point at evidence for each part: a control as it is now, a difference, or a step that really ran. Alter itself
  tests that the evidence exists, and that names, texts and numbers from the goal stand there letter by letter. The panel shows
  each part as shown, not right, or could not be checked, with its evidence. If something is missing, the model gets one chance to
  put it right, again with your approval.
- **You keep the keyboard:** apps are worked in the background and are not brought to the front, so you can go on typing
  elsewhere. Opening an app does bring it to the front.
- **By sight:** what an app draws itself, and Windows therefore does not list, is read from a picture of the window by the local
  model. To press such a thing it finds the spot, looks again at a close-up, and shows you the spot marked on a card. Some programs
  (many games) ignore clicks sent this way; Alter says so when nothing changed.
- **Not isolated:** it works on your real apps.

Tests: `shell-tool/desktop/tests/` (`eval_qwen.py` measures the local model on dummy windows, `eval_check.py` measures whether the final check tells right
work from wrong).

## Alter's browser and Accounts

In the Computer panel, choose **Alter's browser** under "Start in" and write what you want to know or have done on a website.

- **Its own browser:** the Chrome (or Edge) you already have, with a separate profile. Your everyday Chrome is not touched.
- **Accounts:** add a site from a list of nearly 290 apps, or by its address, and press **Sign in**. A plain window opens that Alter has no
  connection to, so it does not see what you type. What is kept is the signed-in session.
- **What Alter may do, per site:** read always or after asking; make changes after asking, always, or never. Sending, posting,
  paying, deleting and signing out ask every time, whatever is set.
- **Money sites are read only.** Alter does not trade, pay or move money there, and only types in search fields. This is fixed in
  code and cannot be switched off; known banks and brokers are treated this way even when you did not add them.
- **Saved passwords** are optional, for ordinary sites only (not money sites or main email). They are kept in Windows Credential
  Manager, filled in only on the exact site they were saved for, after a card, and never shown to the model or the page again.
- **Leaving a private site asks:** once a task has read one of your accounts, opening another site shows the whole address first,
  because an address can carry what was read.
- **Never:** password, code and card fields, downloads, pages on your home network, and Alter's own pages. Questions a page pops up
  are answered with no.
- **Sign out and forget** deletes the account, its password and its sign-in. "When Alter used your accounts" lists every use.
- **Charts and pictures:** every drawing on a page is listed; the model looks at the whole drawing, enlarged. It is good at the shape
  (trend, turning points); values read by eye are only rough, so for exact figures it uses the numbers printed on the page. On money sites drawings are only looked at, never clicked.
- **Long jobs:** up to 200 steps, many pages read in one step, and older pages dropped from memory so it stays fast. The final check
  gets every page that was read.
- **Limits:** some sites may not like an automated browser or may ask you to sign in again. Alter does not try to get around that.

Tests: `test_accounts.py`, `test_web.py`, `test_browser.py`; `eval_web.py` measures the local model on a test site with known answers.

## Mockups and pages, live

Ask for something to look at ("a mockup of a chat app", "a landing page for my shop") and it opens in the **Preview** panel on the
right: at phone width when it is a phone design, and again by itself when it changes. Any `.html` file a command or Code mode makes is
shown too. Pages are kept in `designs/`, with earlier versions. They are served from an address of their own, apart from Alter's, and
cannot read other addresses.

### Design mode

Ask Chat or Code to design a website, app screen, dashboard or document, or turn on the **Design** switch next to Auto-approve to use it for every
request that wants something to look at.

- **Guide and templates:** the model first reads `shell-tool/design/guide.md` and one of four starters in `shell-tool/design/templates/` (website,
  mobile, dashboard, document). Edit these files to change the house style.
- **Look and fix:** each version is opened at 1366px and 390px in the optional mockup browser (setup in [EVALUATION.md](EVALUATION.md)). Code measures
  overflow, contrast, tiny or cut text, icon sizes, tap targets, labels, blocked files and script errors. Then the local model looks at the pictures.
- **Limits:** at most three reviews for one page in one request. Measured faults and serious remarks must be dealt with; milder remarks are advice.
  The reviewer can miss things or be wrong. Pictures are drawn as SVG, not photos. Nothing is sent online.
- **Small changes:** `show_page` takes `edits`, so a fix does not write the whole page again. Earlier versions stay in `designs/`.

Tests: `test_design.py`, `test_pages.py`.

## Share prices and trends

Ask "what is the trend in Reliance over 9 months" or "compare TCS, Infosys and HDFC Bank" in Chat, Code or a browser task.

- **Worked out, not guessed:** Alter fetches the daily prices and works out returns, highs and lows with dates, the moves between turning
  points, 20/50/200-day averages, RSI, volatility and the largest fall. The trend follows from fixed rules. The model only explains it;
  it no longer judges a share from the look of a chart.
- **Covers** Indian and US shares, funds, indices, currencies, commodities and crypto, by name or symbol; Indian listings come first.
- **Source:** Yahoo Finance's public data, which is unofficial, meant for personal use, and can be late, have gaps or change without notice.
  For a single NSE share the last close is compared with the exchange's own daily file. Prices are adjusted for splits, not dividends.
- **Private:** in a chat that has read your accounts, a card shows which names would be looked up first.
- It describes the past and does not tell you to buy or sell.

`test_prices.py` checks the arithmetic on prices with known answers; `eval_prices.py` checks that the model reports it correctly.

## Replies that keep going

- **The PC runs the reply, the page only shows it.** Switch to another app on the phone, lose the connection or close the page: the work goes
  on, and the page catches up when it is back, also on another device. Only Stop ends it.
- **Keep going** (the switch under the message box, on by default): when a job that used tools ends, the local model checks the result against
  what you asked. If something is missing it goes on by itself with another approach. It ends when the goal is met, when only you can help (a
  sign-in, a declined card, a choice), when attempts bring nothing new, after 25 attempts or 4 hours, or with Stop. Approvals stay as they are.

## Very long chats and texts

- **On a website**, such as WhatsApp Web: the browser helper's `collect` scrolls through months of messages by itself and keeps each one
  once. Code does this, not the model, so 3,000 messages of a test page took 50 seconds. It says how far back it got and whether anything may
  be missing.
- **From a file**: `read_long` reads a text file or WhatsApp's exported chat (.txt or .zip) after one approval. This is the most complete way.
- Both study the text part by part and bring the notes together. How many messages, by whom and from when to when is counted in code. People
  are described by how they write and act in the group, without guesses about health, religion, politics or other private matters.
- Collected texts stay in `collected/` on this PC.

`test_replies.py` checks all of this with a stand-in; `eval_goal.py` checks the model's judgement and its study of a made-up half year.

## Lessons from its own work

The **Lessons** panel holds everything Alter has learned, from Chat, Code and computer tasks, in one place: search, approve, edit, pause, delete.

- **Looking back:** when a chat has been quiet for 10 minutes, or a computer task went wrong, the local model checks whether you corrected it, a
  tool failed avoidably, or you stated a lasting wish. Most conversations give no lesson. This is free and stays on this PC, so private chats
  count too.
- **What it never sees:** text from websites, mails, files and apps is left out of that review, so a page cannot teach Alter anything. Lessons
  with figures, names, addresses or paths, or about approvals, safety, passwords or trading, are thrown away in code.
- **Trust:** a new lesson is a suggestion. It is used once you approve it, or when the same thing came up in a second conversation and ten fixed
  requests still go as well with it as without. One that fails to help three times is retired.
- **Use:** at most three lessons that fit are added to a message or task. They go with that message only, so the rest of the conversation stays
  in the model's memory.
- **Scale:** a small database with its own index, no limit on the number. With a million made-up lessons a lookup took about 12 ms and a page of
  the list 0.3 ms. The same lesson learned again is counted, not added.

`test_learned.py` checks the rules; `eval_learned.py` checks what the model learns, and with `speed` the time in a store of a million.

## Morning brief

The **Morning brief** panel shows what moved in your holdings, headlines about them, and emails that seem to wait for you. Make one with a
click, or let it be made every chosen day at a time you set. It is off until you turn it on.

- **Only reads.** It uses the accounts you tick, if their Read setting is Always. It has no tools to click, type or sign in, asks nobody
  anything, and refuses whatever would need a yes. In Gmail it can open only the list, never an email, so nothing is marked as read.
- **In the background:** the browser window stays minimized and does not come to the front.
- **Figures:** Qwen copies names and numbers from what was read; anything that is not in that text is dropped. Moves and totals are worked
  out in code, and a share's market data is used only if its price fits the price on your page. What could not be read or confirmed is listed.
- **Prices and headlines** come from Yahoo Finance, which then gets the names of your shares but no amounts. This is a switch of its own.
- Briefs are kept in `briefs/` on this PC (the last 30). The notification to your phone says only that a brief is ready.
- It needs the PC on and a model loaded; if it was off or busy, a brief is made up to 4 hours late. It does not tell you to buy or sell.

`test_brief.py` checks the rules; `eval_brief.py` makes whole briefs with the local model from a made-up broker and inbox.

In Chat and Code you can ask about the latest brief ("what is in my brief today", "put those holdings in Excel") without your accounts being
read again.

## Files and Windows settings

Ask in Chat or Code: "sort my Downloads by type", "find the PDF with my rent agreement", "undo that", "set the volume to 30", "turn on dark mode".

- **Files:** the model says what it wants, code works out the exact changes, and one card lists every file before anything happens. Nothing is
  overwritten (a taken name becomes "name (2)"), deleting goes to the Recycle Bin, and the last changes can be undone, also from there.
  Windows, programs, app data, hidden files and Alter itself are off limits. Finding files needs no card and reads names, never contents.
- **Settings Alter can change**, each with a card and read back afterwards: dark mode, transparency, file extensions, hidden files, taskbar
  alignment, volume, mute, mouse speed, scroll lines, screen-off and sleep time, wallpaper. For others it opens the right Settings page.
  Security, sign-in, accounts, updates, privacy and network are on neither list.

## Several tasks at once

One browser task and one app task can run at the same time; more wait their turn. With "in the background" the conversation goes on
meanwhile: each task has its own line and Stop button above the message box, and a finished one offers **Ask for the result**. All of them
share one model, so each is slower while others work.

## Excel and Word files

Ask "put my holdings in an Excel file with profit and totals" or "write this up as a Word document" in Chat or Code. The file is made,
checked and opened.

- **Formulas, not typed numbers:** whatever is worked out stays a live formula, so the sheet follows when you change a figure. Totals,
  filters, red and green for losses and gains, charts, and lakh and crore grouping for rupees are included.
- **Checked twice:** Alter works out every formula itself, the installed Excel recalculates the file in the background, and both must
  agree. Word opens its document and the tables are counted. Without Office the answer says that only Alter's own check ran. The check
  covers the arithmetic, not whether the figures that went in were right.
- **Ambiguity is refused:** a rate written as 0.09, which could mean 9% or 0.09%, goes back to the model to be written clearly.
- **Safe:** formulas can only use the sheet's own columns and a few functions, so text from a web page cannot become one. No macros.
- Files are kept in `reports/`, on this PC only; an existing file is never overwritten.

`test_reports.py` (with `--office`, in the real programs) checks the files; `eval_reports.py` checks what the model asks for.

## Apps that are web pages inside, and signing in

- Some Windows apps, such as WhatsApp, are a frame around a web page. Alter reads that page's own buttons, fields and lists too, so it does
  not have to work from pictures. Only a page that the app itself started and that lies inside its window is read.
- Such apps can answer late, so Alter waits up to 3 s for a press to show and for lists to fill. A picture the app has not drawn yet is
  never taken for what the app shows.
- A minimized window is fine: it comes back behind your other windows, is read, and is minimized again when the task ends.
- Each account says whether Alter is **signed in** there. It goes by the name of the cookie a site sets only for someone who is signed in,
  looks after the sign-in window closes and after a browser task, and says so when a site gives no sign it knows.
- **Sign in** can be pressed for several accounts in a row: each opens as a tab in one window. **Done, close it** closes that window, and
  Alter can use its browser again.

## Asking from Chat and Code

You do not have to open the Computer panel: ask in the Chat or Code box, for example "find anything I need to follow up on in Gmail"
or "try the sign-up form of my app on localhost:3000".

- **The model picks the tool:** the terminal for files, folders and Excel or Word files; web search for general questions;
  `use_browser` for websites and your accounts; `use_apps` for Windows apps.
- **Same cards, same rules** as in the Computer panel. A line above the message box shows what it is doing, with **Stop**. Stopping
  the reply stops the task too.
- **An account you did not mention asks first,** whatever its setting, because the model may have been talked into it by a page it read.
- **Private things stay on this PC:** once a Code session has read your accounts or apps, nothing of it is sent to a frontier model any
  more. A chat that has used them is not fact-checked by one. Start a new session or chat to get those checks back.
- **The lock on going online:** web search and every online connector ask Alter's host before anything is sent. Once a chat has read
  one of your accounts or apps, a search goes through only if it says nothing beyond your own words; otherwise a card shows the exact
  text, with Send or Deny. Exact figures, addresses and codes read from an account stay locked in later chats too, until Alter's
  host restarts. If it is not known what a chat has seen, it counts as private. Pages made in such a chat load nothing from the web.
  Commands always show a card, so you can see what they contain.
- One browser or app task runs at a time. Helpers and plan mode do not have these tools.

One answer may use tools up to 60 times, so a job can go from research to a finished file.

`eval_tools.py` measures whether the model picks the right tool.

## Integrations and skills

- **Catalog:** Context7, DeepWiki, Hugging Face, GitHub, Notion, Brave Search, folders on this PC, a memory graph,
  Playwright, step-by-step thinking. Each shows what it can access and what it sends before you add it.
- **Search the open catalogs:** the search box in Catalog also looks through skills.sh and the official MCP registry. Before you add
  something you see who publishes it, what it runs, and for a skill the full text it gives the model. Skills are only installed from
  GitHub. A ✓ means a well-known publisher or the maker of that service; Alter has not checked the others. With nothing typed it shows
  good skills to start with for design, documentation, diagrams, coding and research.
- **Connectors that need your account** can be added with a sign-in: your own browser opens the service's page.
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
- **Generated previews** open on a phone through the authenticated Alter Remote address. The preview runs in a sandbox.
  Live development servers use the host PC's loopback address and can be opened on that PC.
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

<http://127.0.0.1:8091>: installed models with notes, context choices (32K to 1M where the model supports it), start,
stop and switch with live progress, and GPU, RAM and commit status. It starts at sign-in, starts the host, and runs
the self-repair.

## Evaluation tools

`research/frontier-eval/run_ab.py` runs Code mode on tasks with hidden tests in three conditions (local only, local + checks,
local + plan) and reports pass rates, time, steps and frontier cost. `research/frontier-eval/tools/savings.py` prices the local
model's real token use at frontier API rates. Results: [EVALUATION.md](EVALUATION.md).
