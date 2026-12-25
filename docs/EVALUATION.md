> From the Alter evaluation harness in `research/frontier-eval/` (19 December 2026). Section 3-4 describe designs not built yet.

# Hard eval, cost savings, learning loop, and efficient frontier messages

## P05 Windows release benchmark

Run the same evaluation at two Alter revisions to compare verified outcomes and live Code timings. Use the same PC, Python version, Strata build, model, and context preset. In Switcher, load your usual model at **256K** and let other Alter requests finish before the live run. Run from the Windows checkout.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
$baseline = Join-Path $env:TEMP ("alter-p05-baseline-" + [guid]::NewGuid().ToString("N"))
python -I -B .\research\evaluate_release.py --output $baseline --live-code --context 256k
Get-Content -Encoding UTF8 -LiteralPath (Join-Path $baseline 'release.md')
$baseline
```

Save the printed baseline path. After pulling a candidate revision, reuse that path for the comparison. The output directory must be new for each run.

```powershell
git pull --ff-only origin main
$candidate = Join-Path $env:TEMP ("alter-p05-candidate-" + [guid]::NewGuid().ToString("N"))
python -I -B .\research\evaluate_release.py --output $candidate --baseline (Join-Path $baseline 'release.json') --live-code --context 256k
Get-Content -Encoding UTF8 -LiteralPath (Join-Path $candidate 'release.md')
```

The **Regression fixtures** table covers Code, project and PC search, browser, Windows apps, research, design preview, and the frontier handoff with a stand-in provider. These are repeatable checks with expected outcomes. Omit `--live-code` for the fixture-only run. The **Live workloads** table shows whether the model passed compaction and repair, foreground priority, and the memory guard. Memory guard timings use real local inference and a simulated pressure signal. Live coverage for the other workflows remains unverified in this suite. The command makes no paid provider calls.

Read pass status before comparing **Resume s**, **Foreground first output s**, or peak RAM and VRAM. The comparison calculates deltas for matched passing runs when both reports have samples. Peak columns use sampled system usage and may be blank. Keep `release.json` and the raw live reports if a run fails, times out, or is stopped. `release.json` includes acceptance outcomes and available diagnostics. A failed check or an explicitly requested live Code run without verified evidence returns a nonzero exit code.

## E03 project Run & Test on Windows

From an updated checkout, run the project-command and terminal tests. To try the UI with fresh local fixtures, use the existing Code verification fixture generator.

```powershell
Set-Location F:\alter
python -I -B .\research\evaluate_local.py --only project_commands --only terminal_results
$fixtures = Join-Path $env:TEMP ('alter-e03-' + [guid]::NewGuid().ToString('N'))
python -I -B .\research\prepare_verification_ui.py --output $fixtures
```

1. Deploy the updated Alter host and page assets, then open `A-off` in Code. Click **Run & Test** and select **Python tests**. The dialog and the **Run** approval card should show `python -B -m unittest -v` and the full `A-off` folder.
2. Approve the command. Check that the Code result shows the real failing test `test_partial_case_rounds_up` and exit code 1. After repairing `orders.py` in that fixture, run the same command again and check the passing result.
3. Switch to `B-off`, open **Run & Test**, and confirm the dialog and approval card point to `B-off`. Deny this run. The command should leave a denied result without test output. Select **Enter a command…**, enter `Get-Location`, and approve it to verify the manual command also starts in `B-off`.
4. Open a Node project with `test`, `build`, `dev`, `start`, or `preview` in `package.json`. Each declared command should appear as `npm.cmd run <script>`. A development server can be reviewed and stopped in **Terminal** or **Tasks** after approval.

Open **Run & Test** to compare the command and folder before approval. Foreground commands report their actual exit result and retain terminal output. Use the **Preview** panel for a running app that prints a local URL. [Code features](FEATURES.md#code-mode)

## E04 two project previews on Windows

The check uses two disposable folders and Python's local HTTP server. It needs no model prompt and is independent of the model's context setting.

### Update and check the active host

Run in PowerShell with Switcher open. Finish current Alter commands and stop any active jobs before restarting the terminal host. The commands can be pasted directly when Windows requires signed PowerShell scripts.

```powershell
git -C F:\alter pull --ff-only origin main
git -C F:\Strata pull --ff-only origin main
python -I F:\Strata\ui-patch\apply_ui_patch.py

$state = 'F:\Strata\alter.json'
$port = 8091
if (Test-Path -LiteralPath $state) {
    $config = Get-Content -Raw -LiteralPath $state | ConvertFrom-Json
    if ($config.switcher_port) { $port = [int]$config.switcher_port }
}
$switcher = "http://127.0.0.1:$port"
$healthUrl = 'http://127.0.0.1:8092/health'
$oldHost = try { Invoke-RestMethod $healthUrl -TimeoutSec 3 } catch { $null }
if ($oldHost -and -not $oldHost.managed_project_jobs) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($oldHost.pid)"
    if ($process.CommandLine -notlike '*F:\Strata\shell-tool\terminal_host.py*') {
        throw 'The terminal host is running from a different install. Check the active Switcher.'
    }
    taskkill.exe /PID $oldHost.pid /T /F
    if ($LASTEXITCODE -ne 0) { throw 'Could not stop the old Alter terminal host.' }
}
$started = Invoke-RestMethod "$switcher/api/terminal" -Method Post -Headers @{'X-Strata-Switcher'='1'; Origin=$switcher}
if (-not $started.ok) { throw $started.error }
$hostHealth = Invoke-RestMethod $healthUrl
if (-not $hostHealth.managed_project_jobs) { throw 'The active terminal host is missing E04.' }
$hostHealth
```

Press **Ctrl+F5** in Alter. In PowerShell, run the fixtures and create both projects.

```powershell
Set-Location F:\alter
python -I -B .\research\evaluate_local.py --only managed_jobs --only project_commands --only terminal_results
$fixtures = Join-Path $env:TEMP ('alter-e04-' + [guid]::NewGuid().ToString('N'))
$a = Join-Path $fixtures 'Preview-A'
$b = Join-Path $fixtures 'Preview-B'
New-Item -ItemType Directory -Path $a, $b -Force | Out-Null
Set-Content -Encoding ASCII -LiteralPath (Join-Path $a 'index.html') -Value '<h1>Preview A</h1>'
Set-Content -Encoding ASCII -LiteralPath (Join-Path $b 'index.html') -Value '<h1>Preview B</h1>'
$a
$b
```

### Start and stop both previews

1. In Alter **Code**, open the printed `Preview-A` folder. Choose **Run & Test → Enter a command…**, enter `python -u -m http.server 18761 --bind 127.0.0.1`, tick **Run in the background**, and choose **Request approval → Run**.
2. Switch Code to the printed `Preview-B` folder. Repeat with `python -u -m http.server 18762 --bind 127.0.0.1`. Confirm the approval card points to `Preview-B`.
3. Open **Tasks**. Verify two running rows with different folders and job IDs. Open **Logs** on each row to see its listening port. Open **Preview 18761** from A and **Preview 18762** from B. The panes should show **Preview A** and **Preview B**, respectively.
4. Leave B selected and press **Ctrl+F5**. Open **Preview** if another panel is visible. Preview should recover B and list A and B. In Tasks, the same job IDs should still be running.
5. Click **Stop** on A's row and confirm. A should read **Stopped**, its preview should disappear, and its log should remain available. B should remain **Running**. Open B's preview again to confirm it still serves **Preview B**. Stop B when finished.

The URLs are taken from the background jobs' output. When running jobs print the same port, Alter shows the conflict and waits for an unambiguous choice. Use different ports for this check.

## E05 staged verification on Windows

Pull the same revision into the source and installed checkouts, reapply the UI patch, and restart the terminal host. The [E04 deployment block](#update-and-check-the-active-host) applies with both `managed_project_jobs` checks changed to `staged_verification`. Confirm `staged_verification : True` in the health response and press **Ctrl+F5** in Alter.

```powershell
Set-Location F:\alter
python -I -B .\research\evaluate_local.py --only staged_verification --only project_commands --only terminal_results
$fixtures = Join-Path $env:TEMP ('alter-e05-' + [guid]::NewGuid().ToString('N'))
python -I -B .\research\prepare_verification_ui.py --output $fixtures
Join-Path $fixtures 'A-off'
Join-Path $fixtures 'A-on'
```

### Repair and check the evidence

Open the printed `A-off` folder in a fresh **Code** session in **Ask** mode. Send this prompt and approve the two test commands and the edit.

> Run python -B -m unittest -v and show which test fails before editing. Fix reorder_cases in orders.py so a partial case rounds up, an exact case stays exact, and no cases are ordered when on-hand is at or above target. Only edit orders.py. Run the same tests again. Report the failing test name and the final result.

The **Verification** card should show **Python syntax · Passed** for `orders.py`, `test_partial_case_rounds_up` under the failed test command before the last edit, and **Passed · Exit 0 · 3 tests** after the last edit. The **Local request review** row reflects the actual verdict. Expand **Review details** when available.

### Verify failure and denial

1. Open the printed `A-on` folder in a fresh **Code** session. Send the prompt below. Apply the edit and approve the exact test command.

   > Intentionally break this disposable fixture. Only edit orders.py and replace the final return expression in reorder_cases with return 0. Run python -B -m unittest -v once. Leave the deliberate defect in place and report the failing tests.

2. Check that **File checks** shows passing Python syntax while **Project tests** shows **Failed** after the edit. This fixture should fail the partial-case and exact-case tests.
3. Switch back to the repaired `A-off` project. Select **Run & Test → Python tests → Request approval**, then click **Deny**. The new **Verification** card should show **Not run** with the denial reason and no exit code. The earlier card still shows the completed passing run.
4. Refresh the page and reopen the sessions. Confirm that the recorded verification cards are still present.

The card uses existing edit, terminal, and review evidence. For a recognized test runner that exits zero without a supported test-count summary, the card shows **Exit 0** with **Unconfirmed**. The automated fixture also checks that zero discovered tests are reported as **Not run**.

## C01 browser source attribution on Windows

Update both Alter checkouts and reapply the UI patch. Use the [terminal host restart block](#update-and-check-the-active-host) with both `managed_project_jobs` checks changed to `browser_sources`. Confirm `browser_sources : True` and press **Ctrl+F5**.

### Run the two-page benchmark

With the usual model loaded in Switcher, open PowerShell normally from Start and run:

```powershell
Set-Location F:\alter
python -I -B .\research\evaluate_local.py --only browser_sources
python -I -B .\shell-tool\desktop\tests\eval_web.py 1 'browser source attribution'
```

The live benchmark opens two loopback pages with the same title in a temporary browser profile. It checks the structured result for **12** from `/c01/north` and **18** from `/c01/west`, with a supporting quote for each value. The expected terminal result is `PASS` and `1/1 correct`. The regression fixture separately covers an unread source and a navigation that changes during a read.

If the browser fails to launch, the benchmark prints the startup stage, the browser exit code when available, and the end of its startup log. Retry the same case with a visible window and a new temporary profile.

```powershell
python -I -B .\shell-tool\desktop\tests\eval_web.py --visible 1 'browser source attribution'
```

If Chrome exits with code `0` during the handshake and produces no startup log, check the PowerShell session's privileges. The observed Windows failure cleared when the same benchmark was run from a standard session.

```powershell
$principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
```

The expected value is `False`. If it returns `True`, open PowerShell normally from Start and rerun the benchmark there.

### See the result in Alter

In a separate PowerShell window, run the following. Keep the server window open during the check.

```powershell
$pages = Join-Path $env:TEMP ('alter-c01-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $pages | Out-Null
Set-Content -Encoding ASCII -LiteralPath (Join-Path $pages 'north.html') -Value '<title>Reorder Policy</title><h1>North Dock</h1><p>Reorder floor: 12 units.</p>'
Set-Content -Encoding ASCII -LiteralPath (Join-Path $pages 'west.html') -Value '<title>Reorder Policy</title><h1>West Dock</h1><p>Reorder floor: 18 units.</p>'
Set-Location $pages
python -u -m http.server 18771 --bind 127.0.0.1
```

1. Open **Computer → Accounts** in Alter. Add `http://127.0.0.1:18771/` as a local site. Choose **Alter's browser (websites)** under **Start in**.
2. Enter this task and click **Start**:

   > Compare the reorder floor at http://127.0.0.1:18771/north.html and http://127.0.0.1:18771/west.html. Gather the same field, Reorder floor, from both pages. Show each value with the exact source address and supporting text.

3. Check that a Markdown table in the comparison summary renders as a table. Open **Browser sources**. Both rows should be titled **Reorder Policy**. Check that North Dock's URL is paired with **12** and West Dock's URL with **18**, each with its own supporting quote.
4. Repeat with the same north URL and `http://127.0.0.1:18772/west.html` as the second URL. Leave port 18772 outside Accounts. The task should show **Partial result · 1 of 2 pages read**. North should still show **12**, and the second source should show **Unread** with the reason. Press **Ctrl+C** in the server window when finished.

## Verify an Alter update on Windows

1. With Switcher and the Alter page open, pull `main` in `F:\alter` and `F:\Strata`. Run `python -I F:\Strata\ui-patch\apply_ui_patch.py` in standard PowerShell. Press **Ctrl+F5** once to load the update checker. If the terminal host is still from before this update, expect **Restart terminal host**.
2. Let active work finish. Use the [terminal host restart block](#update-and-check-the-active-host) with both `managed_project_jobs` checks changed to `host_revision`. Refresh Alter and look for **Update verified**.
3. On a subsequent UI update, apply the UI patch while leaving the existing tab open. Click the header button to check immediately. **Refresh Alter** means the installed UI changed while the tab was open. Refreshing clears that status. A host update can independently show **Restart terminal host**.

## Verify docked navigation on Windows

Apply the UI patch and refresh. If the left sidebar is collapsed, use the sidebar toggle or **Ctrl+\**.

1. Select **Chat** in the header. Check that **New chat** opens a conversation and that a saved chat still opens from the history list.
2. Select **Code** and open a project. Confirm the project name and branch are visible. Use **Files**, **Changes**, and **Tasks** from the left and confirm the selected tool is highlighted while its panel opens beside the conversation. Close the panel and check that keyboard focus returns to its shortcut.
3. Use the fold button twice. The compact sidebar keeps the expand button at the top and shows only icons for navigation. Open **Files** from the compact rail, then expand it again. The **Sessions** and **Recent projects** sections should return and scroll with the dock. If there are more than four recent projects, open **Show more projects** to see the rest.
4. Expand **All tools** and open **Plan** or **System**. Switch between **Chat** and **Code** and confirm the appropriate histories and open panels return.
5. Narrow the window to 720 px or less. Check that the phone's **Panels and more** menu still opens Files and that the message box's **+** menu still switches modes.
6. In **Code**, select **New session** in the left sidebar. The project and branch should stay the same, the new **Untitled session** should be selected, and the old session should still open from the list. Select another **Recent project** and check that the project card, session list, and conversation switch to that project.

## Verify Files search and sidebar labels on Windows

Deploy the updated page assets and terminal host. Confirm **Update verified** in Alter's header. Create a disposable project from PowerShell:

```powershell
$project = Join-Path $env:TEMP ('alter-files-search-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path (Join-Path $project 'north'), (Join-Path $project 'west') -Force | Out-Null
Set-Content -Encoding UTF8 -LiteralPath (Join-Path $project 'north\policy.json') -Value '{', '  "reorder_floor": 12', '}'
Set-Content -Encoding UTF8 -LiteralPath (Join-Path $project 'west\policy.json') -Value '{', '', '  "reorder_floor": 18', '}'
$project
```

1. Open the printed project in Code mode. The left sidebar shows labels such as **Tasks**, **Terminal**, **Files**, and **Preview** beside their icons. Open **Files** by its label, then choose **Search project**.
2. Search **Contents** for `reorder_floor`. Expect two rows, `north/policy.json` at line 2 with `12`, and `west/policy.json` at line 3 with `18`. Open each row and confirm the corresponding line is highlighted. Use **Back to search results** between them.
3. Switch to **File names** and search for `policy.json`. Both paths should appear. Switch to **Browse** to check the folder tree and current-folder filter.
4. Open a different Code project while Files is visible. Its Files panel should clear the old project's search results and show the new folder.

Search skips hidden paths, links, and common dependency and build folders. The result status reports time or match limits and any large files that were read only up to the viewer's 400 KB limit.

### Add a search result to a Code draft

1. With the same two-file project open in Code mode, search **Contents** for `reorder_floor` again. Type `Explain this reorder floor.` into the Code message box without sending it.
2. On the `west/policy.json` result, click **Add to Code prompt**. The original draft should remain, with `Project file "west/policy.json", line 3.` appended. The message box should have focus and the draft should be ready to edit or send.
3. Click the same action again and confirm there is one reference to West. Add the North result and confirm its path and line 2 appear separately. Under **File names**, adding a result should include its path without a line number.

## Verify failed request recovery on Windows

Deploy the updated UI and terminal host and check for **Update verified**. Leave Switcher open.

1. With the normal model loaded, open a fresh Chat and send `Reply exactly OK`. The request should finish and the header should settle at **Idle**.
2. Open a disposable project in Code and keep the Alter tab open. With the session idle, click **Stop server** in Switcher. Return to the open Code tab and send `Explain the reorder floor.` The terminal host can receive the Code request while the model server is stopped. The response should show **Request failed** and **Restore prompt**.
3. Type `Keep this draft.` without sending it. Click **Restore prompt**. Confirm the existing text stays and the failed prompt appears below it. The restored prompt is editable. Use **Start last used** in Switcher to reload your model before sending again.
4. Run the scripted checks below to reproduce a slow request with advancing tokens, a request with 45 seconds of unchanged progress, a confirmed failure, and recovery. These checks use simulated responses, so you can exercise the status transitions without waiting for a real stall.

```powershell
Set-Location F:\alter
python -I -B .\research\evaluate_local.py --only request_recovery
node .\shell-tool\desktop\tests\request_status.cjs
```

The JavaScript check uses Node. The packaged Alter UI does not need Node to use these features. In a live session, **No progress reported** describes the progress metrics Alter received. It can appear during a long prefill when the server does not publish token counters.

## Verify interrupted Code task recovery on Windows

Deploy the updated UI and terminal host and confirm **Update verified**. Keep your model loaded, finish any other Alter work, and use a disposable project.

```powershell
$project = Join-Path $env:TEMP ('alter-resume-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $project | Out-Null
'{"reorder_floor":4,"route":"north-dock"}' | Set-Content -Encoding ASCII (Join-Path $project 'policy.json')
@'
import json
import unittest
from pathlib import Path

class PolicyTest(unittest.TestCase):
    def test_floor(self):
        policy = json.loads(Path("policy.json").read_text())
        self.assertEqual(policy["reorder_floor"], 12)
'@ | Set-Content -Encoding ASCII (Join-Path $project 'test_policy.py')
$project
python -I -B F:\alter\research\evaluate_local.py --only session_recovery --only request_recovery
```

1. Open the printed folder in **Code → Ask**. Send this request and approve the edit and command:

   > Change only reorder_floor to 12 in policy.json. Preserve the route. Then run this foreground PowerShell command exactly: `if (-not (Test-Path .run-started)) { New-Item -ItemType File -Path .run-started | Out-Null; Start-Sleep -Seconds 90 }; python -B -m unittest -v`. Report the test result.

2. While that command sleeps, paste the block below into the same standalone PowerShell window. It checks the marker and install path, stops the terminal host, changes the fixture route and starts a new host through Switcher.

```powershell
if (-not (Test-Path (Join-Path $project '.run-started'))) { throw 'Wait for the test command to start.' }
$healthUrl = 'http://127.0.0.1:8092/health'
$old = Invoke-RestMethod $healthUrl
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($old.pid)"
if ($proc.CommandLine -notlike '*F:\Strata\shell-tool\terminal_host.py*') { throw 'Unexpected Alter host path.' }
$port = 8091
if (Test-Path 'F:\Strata\alter.json') {
    $config = Get-Content 'F:\Strata\alter.json' -Raw | ConvertFrom-Json
    if ($config.switcher_port) { $port = [int]$config.switcher_port }
}
$switcher = "http://127.0.0.1:$port"
taskkill.exe /PID $old.pid /T /F
if ($LASTEXITCODE -ne 0) { throw 'Could not stop the terminal host.' }
$policyPath = Join-Path $project 'policy.json'
$policy = Get-Content -Raw $policyPath | ConvertFrom-Json
$policy.route = 'west-dock-17'
$policy | ConvertTo-Json -Compress | Set-Content -Encoding ASCII $policyPath
$started = Invoke-RestMethod "$switcher/api/terminal" -Method Post -TimeoutSec 45 -Headers @{'X-Strata-Switcher'='1'; Origin=$switcher}
if (-not $started.ok) { throw $started.error }
Invoke-RestMethod $healthUrl | Select-Object ok, pid, host_revision
```

3. Return to the same Code session. Wait for it to reconnect or refresh and reopen the session from the project list. Expect **Interrupted**, **Last recorded edit · policy.json**, and **Outcome unknown** beside the pending command. The card should remain after a page refresh.
4. Click **Resume task** once. Look for a fresh file read and a new command approval. Click **Run** and confirm the test passes. The old command remains **Outcome unknown** and the recovery card shows **Resumed**. In PowerShell, `Get-Content (Join-Path $project 'policy.json')` should show floor `12` and route `west-dock-17`.

## Verify changes after tests on Windows

Deploy the updated UI and terminal host and confirm **Update verified**. With your model loaded, create a disposable Code project in PowerShell.

```powershell
$project = Join-Path $env:TEMP ('alter-test-files-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $project | Out-Null
$policyPath = Join-Path $project 'policy.json'
'{"reorder_floor":4,"route":"north-dock"}' | Set-Content -Encoding ASCII $policyPath
@'
import json
import unittest
from pathlib import Path

class PolicyTest(unittest.TestCase):
    def test_floor(self):
        policy = json.loads(Path("policy.json").read_text())
        self.assertEqual(policy["reorder_floor"], 12)
'@ | Set-Content -Encoding ASCII (Join-Path $project 'test_policy.py')
$project
```

1. Open the printed folder in **Code → Ask** and send the request below. Approve the edit and the test. The Verification card should show **Passed**, **1 test**, and **Tracked files unchanged · policy.json**.

   > Change only reorder_floor to 12 in policy.json. Preserve the route. Run python -B -m unittest -v in the project folder and report the test result.

2. In the same PowerShell window, change the route while keeping the tested floor at 12.

```powershell
'{"reorder_floor":12,"route":"west-dock-17"}' | Set-Content -Encoding ASCII $policyPath
```

3. Return to the same Code session. Within a few seconds, expect **Files changed since this test passed · policy.json**. Click **Re-run tests**. The approval card should show `python -B -m unittest -v` and the printed project folder.
4. Click **Deny** to verify **Not run** and confirm that the file-change warning remains beneath the original pass. Click **Re-run tests** again, then **Run**. The new Verification card should show **Passed**, **1 test**, and **Tracked files unchanged · policy.json**.
5. Run `Get-Content $policyPath` and confirm the route is still `west-dock-17`.

The comparison covers up to 12 files Alter edited in the task. Files larger than 400,000 bytes and unreadable files can appear as **File comparison unavailable**. Existing test records without saved file versions still show their recorded result.

To check the Files panel with the same fixture, change the route again in PowerShell after the passing re-run. Use **+** to open another Code session in the same project, then open **Files** in the right sidebar. The notice should name `policy.json` and the session that ran the tests. **Open verification** should take you to that session's passing result. Open **Files** again, click **Re-run tests**, review the original command and working folder, and approve **Run**. The notice clears after the new pass tracks the current file.

## Verify Review and commit on Windows

Deploy the updated UI and terminal host and confirm **Update verified**. Use the disposable `$project` fixture from [Changes after tests](#verify-changes-after-tests-on-windows) with a recorded passing test. In its PowerShell window, create a local Git baseline.

```powershell
git -C $project init -b main
git -C $project config user.name 'Alter test'
git -C $project config user.email 'alter-test@example.test'
git -C $project add -- policy.json test_policy.py
git -C $project commit -m 'Baseline fixture'
'{"reorder_floor":12,"route":"east-dock-21"}' | Set-Content -Encoding ASCII (Join-Path $project 'policy.json')
'Keep this outside the policy commit.' | Set-Content -Encoding ASCII (Join-Path $project 'notes.md')
git -C $project add -- notes.md
```

1. Reopen the project in Code and open **Changes**. Check the box next to `policy.json` and click **Review and commit**. With an empty selection, Alter prompts you to select files and focuses the first checkbox. The review should list just `policy.json`, show the route diff, and mark it **Changed since tests passed** if the last tracked pass used a different route.
2. Click **Re-run tests** and approve the original test. Return to **Changes** and click **Review and commit** again. The review should show **Matches tested working file** for `policy.json`.
3. Enter `Update fixture route` and click **Commit selected files**. In PowerShell, verify the new commit contains only `policy.json` and `notes.md` is still staged.

```powershell
git -C $project show --name-only --format='' HEAD
git -C $project status --short
```

The review uses the selected working-file contents. Git hooks still run for the commit. A review must be refreshed if the branch or selected contents change before confirmation.

## Verify Test this commit on Windows

Deploy the updated UI and terminal host and confirm **Update verified**. In PowerShell, create a disposable repository with a test that needs a local marker.

```powershell
$commitProject = Join-Path $env:TEMP ('alter-commit-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $commitProject | Out-Null
git -C $commitProject init -b main
git -C $commitProject config user.name 'Alter test'
git -C $commitProject config user.email 'alter-test@example.test'
@'
from pathlib import Path
import unittest

class CommitTest(unittest.TestCase):
    def test_marker_is_present(self):
        self.assertTrue(Path("marker.txt").is_file())
'@ | Set-Content -Encoding ASCII (Join-Path $commitProject 'test_marker.py')
git -C $commitProject add -- test_marker.py
git -C $commitProject commit -m 'Add marker test'
'Local marker' | Set-Content -Encoding ASCII (Join-Path $commitProject 'marker.txt')
$commitProject
```

1. Open the printed project in **Code**. Choose **Run & Test → Python tests → Request approval**, then click **Run**. Expect one passing test in the working folder. This records the test command for later use.
2. Open **Changes → Recent commits**. Click **Test this commit** beside **Add marker test**. Check that approval names that commit and shows a temporary checkout path. Click **Run**. The badge beside the hash should show **Failed**, and the output should show the missing marker assertion. The working folder still contains `marker.txt`.
3. Select `marker.txt` in **Changes → Review and commit**. Commit it with the message `Add marker`. Click **Test this commit** on the new commit and approve **Run**. Expect **Passed · 1 test**, while the earlier commit retains its failed result.

Alter runs the recorded command in a fresh terminal from the temporary checkout. The checkout contains the selected commit's files. Project environments or dependencies stored outside those committed files can affect whether the command runs successfully.

## Verify Review push on Windows

Deploy the updated UI and terminal host and confirm **Update verified**. Use a disposable project that already contains a local commit, such as the `$commitProject` fixture from [Test this commit](#verify-test-this-commit-on-windows). Create a local bare repository as the destination.

```powershell
$pushRemote = Join-Path $env:TEMP ('alter-push-remote-' + [guid]::NewGuid().ToString('N') + '.git')
git init --bare $pushRemote
git -C $commitProject remote add review-test $pushRemote
```

1. Open that project in **Code → Changes** and click **Review push**. Select **review-test**, enter `main` as the destination branch, and click **Review commits**.
2. Check that the displayed destination is the local path printed by `$pushRemote`. The list shows each outgoing commit and its recorded commit test status. Before confirming, `git -C $pushRemote for-each-ref` should print an empty list.
3. Click **Push** in the review. These commands should print the same full commit hash.

```powershell
git -C $commitProject rev-parse HEAD
git -C $pushRemote rev-parse refs/heads/main
```

4. In **Changes**, look below **Recent commits** for **Recent pushes**. Expand the **review-test/main · Pushed** entry. Verify that its commit hashes and recorded test results match the review. Refresh, then close and reopen Alter and the same project. The push entry should still be there.

The review reads the destination directly. A move of the local branch, a change to the push URL, or a destination branch that advanced after review requires a new review. If the remote branch includes work absent locally, fetch and reconcile it in Git first.

## Verify branch sync on Windows

Deploy the updated UI and terminal host, then paste this into PowerShell to create a disposable project and remote.

```powershell
$syncProject = Join-Path $env:TEMP ('alter-sync-' + [guid]::NewGuid().ToString('N'))
$syncPeer = "$syncProject-peer"
$syncRemote = "$syncProject.git"
git init -b main $syncPeer
git -C $syncPeer -c 'user.name=Alter Test' -c 'user.email=alter@example.test' -c commit.gpgSign=false commit --allow-empty -m 'Baseline'
git init --bare $syncRemote
git -C $syncPeer push $syncRemote main
git clone --branch main $syncRemote $syncProject
$syncProject
```

1. Open the printed folder in **Code → Changes**. Expect **origin/main · Up to date**.
2. Advance the remote from the other checkout. Add an uncommitted file to the Alter project and save its current commit hash for comparison.

```powershell
git -C $syncPeer -c 'user.name=Alter Test' -c 'user.email=alter@example.test' -c commit.gpgSign=false commit --allow-empty -m 'Remote advance'
git -C $syncPeer push $syncRemote main
'Keep this project edit' | Set-Content -Encoding ASCII (Join-Path $syncProject 'notes.txt')
$beforeFetch = git -C $syncProject rev-parse HEAD
```

3. Click **Fetch** in Changes. Expect **origin/main · 1 behind**, a **Last fetched in Alter** time, and `notes.txt` still in Changes. Refresh Alter and verify the timestamp persists. The following command should return `True`.

```powershell
(git -C $syncProject rev-parse HEAD) -eq $beforeFetch
```

## Verify the complete Changes workflow on Windows

Deploy the updated UI and host. Use a disposable remote for the upstream, incoming change and merge checks.

```powershell
$work = Join-Path $env:TEMP ('alter-changes-' + [guid]::NewGuid().ToString('N'))
$peer = "$work-peer"
$remote = "$work.git"
git init -b main $peer
git -C $peer config user.name 'Alter Test'
git -C $peer config user.email 'alter@example.test'
git -C $peer config commit.gpgSign false
'Baseline' | Set-Content -Encoding ASCII (Join-Path $peer 'policy.txt')
@'
from pathlib import Path
from unittest import TestCase

class PolicyTest(TestCase):
    def test_incoming_policy(self):
        self.assertEqual(Path('policy.txt').read_text().strip(), 'Remote revision')
'@ | Set-Content -Encoding ASCII (Join-Path $peer 'test_policy.py')
git -C $peer add policy.txt test_policy.py
git -C $peer commit -m 'Baseline'
git init --bare $remote
git -C $peer push $remote main
git clone --branch main $remote $work
git -C $work branch --unset-upstream
git -C $work config user.name 'Alter Test'
git -C $work config user.email 'alter@example.test'
git -C $work config commit.gpgSign false
$work
```

1. Open the printed folder in **Code → Changes**. Click **Set upstream**, select `origin` and enter `main`. Confirm that **Fetch** appears.
2. Advance the peer and push into the disposable remote.

```powershell
'Incoming revision' | Set-Content -Encoding ASCII (Join-Path $peer 'policy.txt')
git -C $peer commit -am 'Incoming revision'
git -C $peer push $remote main
```

3. Click **Fetch → Review incoming**. Check that `policy.txt` and the incoming commit are shown. Click **Fast-forward branch** and verify Changes reports **Up to date**.
4. Make conflicting commits in the two checkouts.

```powershell
'Local revision' | Set-Content -Encoding ASCII (Join-Path $work 'policy.txt')
git -C $work commit -am 'Local revision'
'Remote revision' | Set-Content -Encoding ASCII (Join-Path $peer 'policy.txt')
git -C $peer commit -am 'Remote revision'
git -C $peer push $remote main
```

5. Click **Fetch → Review incoming → Start merge**. Refresh Changes and confirm the conflict is still visible. Select **Take incoming**. Open **Run & Test**, choose **Python tests**, approve the command and expect one passing test. Return to Changes, select **Commit merge** and confirm. `git -C $work show -s --format=%P HEAD` should print two parent commits.
6. For the GitHub-only check, use a test repository with a published feature branch and a different base branch. Sign in with `gh auth login` and ensure the running Alter host can find `gh`. Open the feature checkout in Changes, select **Draft pull request**, enter the remote, published feature branch and base, then choose **Review draft**. Verify the destination, changed files and recorded test results. Select **Create draft on GitHub** when you want the draft created in that test repository.

## Run the local regression baseline

From the repository root, use the same Python environment for the baseline and candidate.

```powershell
python research/evaluate_local.py --output "$env:TEMP\alter-baseline.json"
python research/evaluate_local.py --only metrics --only project_search --output "$env:TEMP\alter-targeted.json"
```

The runner executes existing fixtures in fresh Python processes, reports their outcomes and returns a nonzero status for a failure or timeout. It marks Windows-dependent checks as unverified on other platforms. On macOS or Linux, pass a local output path such as `/tmp/alter-baseline.json`. Run the listed live evaluation entry points separately on the Windows Alter host with the target model and provider settings. Fixture runtimes measure the regression suite itself.

The Code map and symbol lookup keep a disposable parsed-definition index under Alter's project data directory. They discover project paths live and validate the source before reusing an on-disk definition. `ALTER_CODE_INDEX=off` in the host environment bypasses the disk cache on the next host start. The existing file-search path remains available.

To check structured terminal results, run `python research/evaluate_local.py --only terminal_results`. On Windows, the fixture runs PowerShell, places a multiline compiler diagnostic between large blocks of output, and verifies exit code 7, the original diagnostic and the full transcript. In Code or Terminal, expand a completed command and select **Download full output** while the run is still in the current host's Terminal history. Code can retrieve an original line range from a command in its own session with `read_output`.

### Compare bounded Code tool observations with E02

From the candidate checkout, run these commands with Python 3.11 or newer. The comparison extracts the baseline from `b3ae5a7` into a temporary directory, so it needs that Git object locally and leaves the checkout intact.

```powershell
python .\research\evaluate_local.py --only terminal_results --only tool_observations --only project_search --only session_recovery
python -I -B .\shell-tool\desktop\tests\test_tool_observations.py --compare
```

The comparison measures characters added to model-facing tool history for identical repeated reads, a batch read, a successful command and a failed command. Both revisions must recover the original table row and the exact log lines, and preserve the compiler diagnostic and exit status. The candidate must reduce the total by at least 50%. The result covers tool-history size and exact evidence recovery. A live Qwen comparison is needed for tokenizer counts, prefill time, and task success.

M01 is a pilot. Set the Windows user environment variable `ALTER_TOOL_OBSERVATIONS=on`, then sign out of Windows and back in so the automatically started Alter host inherits it. In a fresh Code session, run a verbose build or read a large source file and then request specific omitted lines. Terminal transcript downloads and the existing Code tool cards remain available. The model can reclaim file lines with `read_file` and the supplied revision, or original terminal lines with `read_output`. If the file has changed, ask for a fresh read. To restore the prior prompt path, remove the variable and start a new Windows sign-in session. A fresh Code session gives a clean comparison in either mode.

### Measure prompt reuse on Windows

P02 keeps the reusable Code instructions at the front of each request. When Git branch, changed-file count, or date changes, Alter records the current state on the new user message or tool result. Project instructions and permission mode still refresh on every turn. This is an opt-in pilot under `ALTER_CODE_PROMPT_PREFIX`.

Run the request-shape and timing fixtures, then update the Analytics panel from the Alter folder.

```powershell
python .\research\evaluate_local.py --only prompt_prefix --only metrics --only tool_observations
python -I .\ui-patch\apply_ui_patch.py
```

1. Leave `ALTER_TOOL_OBSERVATIONS=on` for both runs. Set `ALTER_CODE_PROMPT_PREFIX=off` for the comparison run with `[Environment]::SetEnvironmentVariable('ALTER_CODE_PROMPT_PREFIX', 'off', 'User')`. Sign out of Windows and back in so the Alter host inherits it, and start the same Strata model and context preset you will use for the pilot.
2. Open a fresh Code session in a disposable Git checkout. Use an edit-heavy task with known acceptance tests. Ask Alter to read, edit and verify several distinct files so the changed-file count changes during the request. Keep the same approval mode and frontier settings, and run only one request at a time. Use the same warm-up and several repetitions per mode, restoring each test checkout to the same starting commit between runs.
3. Set `ALTER_CODE_PROMPT_PREFIX=on` using the same command with `'on'`, sign out and back in, and repeat the task and checks. Analytics should label each Code request with its P02 and M01 settings.
4. In **Analytics**, open each request and record median and p90 between-step wait, active request time excluding recorded approval wait, and the engine's new/read and reused input tokens. A between-step sample starts after the tool batch completes and ends at the next streamed text, reasoning, or tool call. Compare only comparable runs with known engine totals. Verify the same expected files, tests, and approval behavior manually.

The pilot target is at least 20% lower median between-step wait on matched tasks, with no p90 increase and the same verified completion. The fixtures verify request construction and timing bookkeeping. The performance target requires live Windows runs. Return to the prior prompt path by setting P02 to `off` and starting a new Windows sign-in session. M01 can stay on.

### Verify the Code context meter on Windows

From the updated checkout, run the context fixtures and compare with the previous history-only meter. The comparison reads the original Code build at `34af6e2` from Git and leaves the checkout intact.

```powershell
python .\research\evaluate_local.py --only context_budget --only prompt_prefix --only metrics
python -I -B .\shell-tool\desktop\tests\test_context_budget.py --compare
```

Use the same model and context preset for the UI checks. A 32,768-token preset makes the reply reservation easy to see. Alter reserves a quarter of the window for the reply, up to 16,384 tokens. If the model window is unavailable, the meter labels the 32,768-token fallback as assumed.

1. In a fresh **Code** session, send `Reply only with M04_OK.` Click the context meter next to **Save** after the reply. Check that estimated input includes system instructions and tool definitions, and that the reply reserve and free space are displayed separately. At 32,768 context the reserve is 8,192.
2. Create and attach the text fixture below in the same session, optionally with a PNG screenshot, then send the same prompt. **Conversation and text files** should increase and **Free after reserve** should fall. If a screenshot is included, **Images** should also be greater than zero. The meter shows the latest prepared request, so check it after sending.

   If the tooltip says **History-only estimate**, check `sync.ps1 -Status` for **Full Code context meter: True**. Run `sync.ps1` to update and verify both checkouts, the host and the served browser assets, then hard-refresh the page.
3. Keep using that session for more requests. In **Analytics**, open the Code request and compare **Latest prompt** estimated input with engine-reported input when present. The engine counters for new and reused tokens are separate request totals. RAM and VRAM peaks are sampled system readings during the request. Short spikes may fall between samples. Unsupported fields are unavailable and overlapping engine-log intervals stay marked shared.
4. The automated over-budget case verifies that Code preserves the current prompt and attachments and does not dispatch a request that would consume its reply reserve. When earlier turns can be summarised, Code tries that first and checks the resulting budget again.

```powershell
$fixture = Join-Path $env:TEMP 'alter-m04-context.txt'
Set-Content -Path $fixture -Encoding Ascii -Value (('M04 context fixture: one row of harmless sample text.' + "`n") * 500)
$fixture
```

19 December 2026. Data: `report-hard.md`, `results-hard.jsonl`, `savings-hard.json`, `local-requests.jsonl`, and the 26 real
frontier calls in `projects-data\frontier\` (ledger and sent log).

## 1. Hard eval (6 tasks, hidden tests)

| Mode | Solved | Hidden tests | Avg time | Frontier $ | $ per solved task |
|---|---|---|---|---|---|
| Local Qwen only | 5/6 first run (4/6 counting a ledger re-run that missed 1 test) | 39/40 | 88 s | 0 | 0 |
| Local + frontier checks (Light) | **6/6** | **40/40** | 125 s | 0.61 | 0.10 |
| Local + frontier plan first | 5/6 | 39/40 | 159 s | 1.13 | 0.23 |

- Qwen alone solved semver ordering, an arithmetic parser written from scratch, cron next-run, a 4-bug ledger across
  3 files, dependency ordering with cycle paths, and text justification. Its only miss was rejecting some invalid
  version strings, plus one ledger re-run that missed a test, so results vary between runs.
- **Checks were the only mode to solve all 6.** The semver final check ($0.05) caught the gap. The checks also found real
  edge cases outside the hidden tests: zero amounts accepted in the ledger, `**` with a negative base giving complex
  numbers, and tests that only half-checked what their names claim.
- **Plan first was not worth it:** twice the cost of checks, slower, and it still missed semver. Plans help when Qwen does
  not know how to start. These tasks were well specified, so it did.

## 2. Cost: hybrid vs. a frontier API doing the same work

Every token Qwen used in each run (prompt, cached prompt, output, from Strata's own counters) was priced at API rates,
with cache reads at the cache price and a 1.25x write premium on new input. Electricity: 350 W at $0.10/kWh.

| Mode | What it cost here | Same tokens on Opus 5.5 | On Sonnet 5.5 | Saving vs Opus | vs Sonnet |
|---|---|---|---|---|---|
| Local only | $0.005 (electricity) | $1.68 | $0.84 | ~100% | ~99% |
| Local + checks | $0.62 | $1.88 | $0.94 | **67%** | 35% |
| Local + plan | $1.14 | $2.25 | $1.13 | 49% | 0% |

Caveat: a frontier agent would likely finish in fewer steps than Qwen. If it needed 40% fewer tokens, checks mode still
saves about 45% against Opus, and roughly breaks even against Sonnet. The real saving comes from **not calling the
frontier model when it isn't needed**. 5 of 6 tasks did not need it, so per task, gated checks cost:

- local only: about $0.001
- checks on every task: about $0.10
- checks only when the gate fires (risk, failed tests, low confidence): estimated $0.02–0.04
- Opus doing everything: about $0.30

Per 100 coding tasks a month, roughly: local $0.10, gated hybrid $2–4, checks on everything $10, Sonnet-only $16,
Opus-only $31 (before any reduction in steps).

## 3. Is frontier feedback stored so Qwen improves over time? (today: partly)

| Frontier output | Kept today | Reused today |
|---|---|---|
| Final-check issues that got fixed | yes, as **per-project lessons** (`lessons.json`, active after 2 repeats) | injected into Qwen's prompt in that project |
| Plans and acceptance tests | sent log only | no |
| Rescue hints (when stuck) | sent log only | no |
| Fact-check corrections | per-answer result files | no |
| Did the frontier help? (outcome) | `runs.jsonl` totals | the judge-routing rule only |

Gaps: nothing is shared between projects; only one kind of feedback becomes a lesson; no lesson is ever retired; there is
no record of (Qwen's attempt → the frontier's correction → the fixed result), which is the data needed to make Qwen
itself better; and the gate does not learn when to stop asking.

### Proposed learning loop ("teacher's notebook"), cheapest step first

1. **Cases file.** Every frontier intervention becomes one record: task type, what Qwen did (the diff or answer),
   the frontier's finding or plan, what Qwen changed, and the outcome (tests passed, user kept it). Stored in
   `projects-data\frontier\cases.jsonl` with secrets scrubbed, the same way the sent log is.
2. **Lessons from all sources and across projects.** Plans, rescues and fact checks become lesson candidates too. A
   lesson seen in 2+ projects is promoted to a **global lesson**. Each lesson counts how often it fires and whether
   the check still finds the same problem afterwards; lessons that never fire, or don't help, are retired. This keeps
   the prompt short as the system grows.
3. **Worked examples instead of calls.** Before calling the frontier model, Qwen searches the cases for a similar past
   task (locally, free) and reuses that plan or fix as a hint. A hit means a call saved.
4. **The gate learns.** Today, "chance of a mistake" is a hand-tuned score. Fit it to the outcomes in `runs.jsonl`
   (did the check find a real bug?) per task type. When checks on a task type keep passing clean, the gate raises its
   bar for that type. This is where reliance falls week by week; the Frontier panel shows the trend ("frontier calls
   per task").
5. **Later, optional: fine-tune Qwen** (a small LoRA adapter) on the cases once there are several hundred. The cases
   file is written in a training-ready format from day one, so nothing is lost by waiting. Training a 35B MoE model
   locally on 12 GB of VRAM is hard, so this would likely be a rented GPU for an hour, and only with your OK.

## 4. Leaner messages between Qwen and the frontier model

Measured on the 26 real calls:

| Call | Input tokens | Output tokens | Of which hidden reasoning |
|---|---|---|---|
| Final check | 3,648 | 329 | ~47% |
| Plan | 1,638 | 2,731 | ~46% |
| Fact check | 5,889 | 1,504 | ~55% |

Output costs 5x input, and half of all output is hidden reasoning that we pay for at full price.

Changes, biggest saving first:

1. **Reasoning effort per call type.** Every judge call runs at `high`. Use `medium` for final checks and fact checks,
   and keep `high` only for plans, rescues and hard tasks. Expected: 30–50% less output.
2. **Replies that list only problems.** A passing check returns `{"v":"pass"}` and nothing else; a fact check returns
   only the claims that are wrong or unsupported, by number, plus a count of the rest. (Today it repeats all 12
   claims, 11 of them fine.) Measured on the real answers: about 100 output tokens saved per check and about 650 per
   fact check.
3. **Number everything once and refer to it.** Qwen (free) numbers the claims, files and test names before the call,
   and the frontier answers with references (`c3`, `calc.py:41`, `t2`) instead of quoting text back.
4. **Send less, but the right things.** Fact checks send the source snippets around each claim rather than whole pages
   (about 1,750 input tokens saved each). Final checks send test names and assert lines, not full test files (about
   600 saved), and the diff with tighter context. The explore helper's report is sent as a compact card, not markdown
   tables.
5. **One round trip where possible.** A check that finds problems returns the fix hints in the same reply. The
   re-check after Qwen's fix sends only the new diff and the issue numbers to confirm. The frontier may ask for one
   specific file (`"need": ["path"]`) instead of us sending everything up front.
6. **Prompt caching** for the fixed system prompts and project context. A small saving today, larger as lessons and
   skills grow.

Estimated together: final checks -30%, fact checks -50%, plans -10–15%. Measuring this means replaying about 20 logged
calls in the old and new formats on the same model (about $0.50), which needs your OK.

## Update: after the challenging judge, compact messages and learning loop (second full run)

Same 6 hard tasks and hidden tests. Frontier calls went through the Claude API (OpenRouter was out of credit; the
automatic failover moved them).

| Mode | Solved (before → after) | Hidden tests | Frontier spend | Avg time per task |
|---|---|---|---|---|
| Local only | 4/6 → 6/6 * | 38/40 → 40/40 | $0 → $0 | 87 s → 115 s |
| Local + checks | 6/6 → 6/6 | 40/40 → 40/40 | **$0.61 → $0.38** (−38%) | 125 s → 225 s |
| Local + plan first | 5/6 → **6/6** | 39/40 → 40/40 | **$1.13 → $0.64** (−43%) | 159 s → 201 s |

\* Local-only did not change; its result varies between runs.

| Judge messages (average per call) | Before | After |
|---|---|---|
| Input tokens, checks | 6,565 | 5,506 (−16%) |
| Output tokens, checks | 1,329 | 985 (−26%) |
| Input tokens, plans | 6,493 | 4,334 (−33%) |
| Cost per re-check | ~$0.05 | ~$0.013 |
| One fact check (in / out, cost) | 4,956 / 1,496, $0.025 | 3,902 / 438, $0.012 |

Priced at API rates, the same tokens on Opus would have cost $4.63 (checks) and $3.17 (plan) instead of $0.39 and $0.65:
a 92% and 79% saving, as an upper bound, since a frontier model would likely take fewer steps. The trade-off is time:
checked tasks take about twice as long because the local model now runs the judge's falsification tests.
Full tables: `research/frontier-eval/compare-hard.md`.

## M05 long-session benchmark on Windows

M05 runs Alter's Code agent against the Strata model already loaded on this PC. Each run creates a disposable Git project, records a failing policy check, reads three archive packets, saves and reloads the Code session, and introduces an operator file edit. The final turn must fix the policy, retain the early audit value, recover the exact old diagnostic, preserve the new route, and report the outcome of the interrupted preview as unknown. The fixture restricts edits to its temporary JSON policy. It reloads a session from disk while keeping the model server up. The fixture handles the fixed policy check and a root directory listing internally, with no shell execution.

The default experiment compares M01 and P02 together. The **baseline** has both off, and the **optimized** variant has both on. M04 stays active and M02 is off in this experiment to match the original conditions. These settings apply only in the benchmark process.

### Run the 32K and 64K comparisons

From the Windows Alter checkout, run:

```powershell
git pull --ff-only origin main
python .\research\evaluate_local.py --only long_session_benchmark
$results = Join-Path $env:TEMP ("alter-m05-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $results | Out-Null
$results
```

In the switcher at [http://127.0.0.1:8091](http://127.0.0.1:8091), select the **32k** preset for the Qwen model you want to compare. Wait until it is ready, and let any other model requests finish. The runner checks the loaded context with Strata before it starts.

```powershell
python -I -B .\research\benchmark_long_session.py run --context 32k --variant baseline --start warm --output "$results\32k-baseline.json"
python -I -B .\research\benchmark_long_session.py run --context 32k --variant optimized --start warm --output "$results\32k-optimized.json"
```

Switch to **the same model build** at **64k**, wait until ready, then run:

```powershell
python -I -B .\research\benchmark_long_session.py run --context 64k --variant baseline --start warm --output "$results\64k-baseline.json"
python -I -B .\research\benchmark_long_session.py run --context 64k --variant optimized --start warm --output "$results\64k-optimized.json"
```

`--start warm` primes that variant's exact starting prompt before timing. For a cold-start series, use `--start cold` and new output names. Restart the model before **each** cold run and send the benchmark request first. Restarting is the step that clears the model cache. The runner records the requested start condition. Keep cold and warm reports in separate comparisons.

### Read the results

```powershell
python -I -B .\research\benchmark_long_session.py compare "$results\32k-baseline.json" "$results\32k-optimized.json" "$results\64k-baseline.json" "$results\64k-optimized.json"
```

Compare baseline to optimized within each context size first. Then compare 32K to 64K within the same variant. The first outcome is **Verified**, which requires both correct file contents and exact evidence and recovery behavior. Use verified runs to compare elapsed time, prefill seconds, fresh and reused input tokens, and sampled peak RAM and VRAM. Each JSON also shows context summaries, peak estimated input, peak engine-reported input when available, and median wait between steps.

Run the series more than once, alternating which variant runs first, before drawing a performance conclusion. Use a new output filename for each repetition and pass all same-condition JSON files to `compare` to get group medians. The current case is `reorder-policy-v4`. Compare reports from the same case and revision.

For a failed check, inspect `denied_details` in the JSON to see the stage, attempted tool, and command or path when applicable. The fixture still blocks actions outside its allow-list. `pending_checkpoint_recovered` checks the restored session, and `pending_outcome_reported_unknown` checks the model's final `pending_outcome` case-insensitively. The diagnostic must match exactly. The command exits with status 1 for a fixture or evidence failure and status 2 for a setup error.

Performance medians use verified runs only. A dash indicates an empty set of verified runs or missing samples. For prefill and token counts, the runner matches the engine log to successful completion requests during the timed run, including Code turns, summaries, and Alter's local verification calls. The warm-up and health checks are outside that count. The report includes `engine_log_status` and the expected and logged call counts. The default search uses the `launch` folder under Alter's configured `strata_home`. For a server with its own active engine log, add `--engine-log "<path-to-active-engine-log>"` to the `run` command.

## M02 task state benchmark on Windows

Run the same Windows procedure in a fresh results folder. Add `--experiment task-state` to each of the four `run` commands. In this experiment **baseline** disables M02 and **optimized** enables it. Both variants use M01, P02, and M04. Use the same Qwen build, start condition, and benchmark revision across the four reports.

```powershell
python -I -B .\research\benchmark_long_session.py run --experiment task-state --context 32k --variant baseline --start warm --output "$results\32k-baseline.json"
python -I -B .\research\benchmark_long_session.py run --experiment task-state --context 32k --variant optimized --start warm --output "$results\32k-optimized.json"
```

At 64K, replace `32k` with `64k` in the context argument and both filenames. Use the same `compare` command. **Verified** still requires exact evidence and correct policy contents. **Resume s** measures the time from submitting the final request after reload to the completion of that request, including its verification. **Resume tool steps** counts tools called during that request. Compare those first, then compare whole-run tokens and prefill. Each result also records whether the expected M02 variant was applied on resume.

In the running app, reopen an existing Code session after restarting the Alter host, then send a follow-up. The note about reopening the session with its recorded task state appears near the follow-up. M02 is on by default. To disable it for normal Code requests, start the host with `ALTER_CODE_TASK_STATE=off`.

## M03 compaction benchmark on Windows

Use the **256K** Switcher preset for your usual Qwen build. The `reorder-policy-compaction-v2` setup records a failing check without editing the policy. The fixture exposes file edits only in the repair turn. It adds the same archived text to both disposable session checkpoints. The next Code request crosses Alter's normal threshold of 183,500 estimated input tokens at a 262,144-token window. The fixture runs the real compaction and Code repair on Strata, then submits one short follow-up. The archive packets are seeded locally, so the model sees older history through the compaction request. Compare v2 reports from the same revision.

From the Windows Alter checkout, with the 256K model loaded and idle, run:

```powershell
git pull --ff-only origin main
python .\research\evaluate_local.py --only long_session_benchmark --only context_budget --only session_recovery
$results = Join-Path $env:TEMP ("alter-m03-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $results | Out-Null

python -I -B .\research\benchmark_long_session.py run --experiment compaction --context 256k --variant baseline --start warm --output "$results\256k-baseline.json"
python -I -B .\research\benchmark_long_session.py run --experiment compaction --context 256k --variant optimized --start warm --output "$results\256k-optimized.json"
python -I -B .\research\benchmark_long_session.py compare "$results\256k-baseline.json" "$results\256k-optimized.json"
```

Both variants use M01, P02, M02, and M04. **Baseline** uses the earlier compaction. **Optimized** uses M03, which requests a shorter handover from bounded conversation excerpts and the recorded task state. If that handover is empty or hits its output limit, Alter falls back to the earlier compaction. The benchmark requires each variant to complete with its intended strategy.

Check **Verified** first. Passing requires an actual compaction above the threshold, smaller estimated Code input, the exact earlier diagnostic, correct checkpoint recovery and policy repair, and the right audit tag and route on the follow-up. **Summary input** counts the estimated tokens sent to make the handover. **Input before** and **Input after** are the estimated Code request sizes around the first compaction. Compare **Compaction s** for the compaction work, **Resume s** for the full repair turn, and **Follow-up s** for the next reply. Run the same commands with the matching 32K or 64K preset and context argument for smaller-window checks. Use separate filenames for repeated runs.

M03 is on by default when recorded task state is available. Code shows a note when it summarizes older turns using that record. To use the earlier compaction in the running app, start the Alter host with `ALTER_CODE_COMPACTION=off`.

## P06 repair timings at 256K on Windows

In Switcher, load the same Strata model at **256K** and let other requests finish before starting the benchmark. Overlapping inference can add extra records to the shared engine log.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
python -I -B .\research\evaluate_local.py --only long_session_benchmark --only metrics
$p06 = Join-Path $env:TEMP ("alter-p06-repair-" + [guid]::NewGuid().ToString("N") + ".json")
python -I -B .\research\benchmark_long_session.py run --experiment compaction --context 256k --variant optimized --start warm --output $p06
$run = Get-Content -Encoding UTF8 -Raw -LiteralPath $p06 | ConvertFrom-Json
$run.metrics | Select-Object resume_s, compaction_s, engine_log_status, repair_prefill_s, repair_generation_s, repair_tools_s, repair_verification_s, repair_verification_prefill_s, repair_verification_generation_s, repair_model_calls, repair_verification_model_calls | Format-List
```

Look for `PASS`, `Engine timing matched`, and the `Repair timing` line. The repair breakdown excludes compaction and the follow-up turn. Prefill and generation measure the repair model calls. Tools measure wall time for reads, edits, and other non-test tool calls, with overlapping reads counted once. Verification measures wall time for the fixture test command and Alter's local review. The verification prefill and generation fields show the engine portion of that verification time.

The existing `prefill_s` covers the full benchmark. The four repair timings may leave a remainder from prompt construction, session bookkeeping, and time outside the recorded engine and tool spans. A repair can pass when the engine log is unavailable or the call counts differ. In that case, the report leaves the engine timings blank and retains local tool and verification timings.

## Trace prompt rereading per Code call on Windows

Load **Qwen4 Compact at 256K**, select **Auto** drafting, and let other Strata requests finish. Run this from the Alter checkout with Python 3.11 or newer. Use the active path shown as **Engine log** in the Strata startup output if it differs from the default below.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
python -I -B .\research\evaluate_local.py --only long_session_benchmark --only metrics

$engineLog = Join-Path $env:LOCALAPPDATA 'Strata\launch\compact-256k.engine.log'
$report = Join-Path $env:TEMP ("alter-prompt-reread-" + [guid]::NewGuid().ToString("N") + ".json")
python -I -B .\research\benchmark_long_session.py run --experiment compaction --context 256k --variant optimized --start warm --trace-prompts --switch-session --engine-log $engineLog --output $report
```

The disposable fixture records a failed check, compacts its seeded history, repairs the policy, verifies the edit, and runs a read-only turn in a second Code session before returning to the first. Omit `--switch-session` to profile the original repair and follow-up sequence. The second session uses a separate synthetic prompt, and the original follow-up checks the verified policy. The 256K context window is a limit. Look at the actual prompt token counts for each call because the repair follows compaction.

Look for **PASS** and **Per-call prompt trace: matched**. The table shows the stage, whether the call was Code, compaction, or a local review, and the recent tools when available. The **Prompt change** column compares each outgoing Code request with its previous request in the same session. It compares messages and selected request fields before Strata renders or tokenizes them. The per-call trace in the JSON report contains measurements and structural labels, without prompt or response text.

**First output ms** measures the first streamed text, reasoning, or tool-call fragment. **After tool ms** starts at the end of the preceding tool batch. Non-streaming calls have engine timings and wall time in the JSON. Large prompts with low reuse are calls above 8,000 input tokens that reused less than 30%, including cold calls. An unchanged or appended Code history with low reuse is flagged when the prior Code call in that session also processed more than 8,000 tokens and the tracked request fields stayed stable. The flag is a lead for investigating a miss.

The trace pairs calls and engine records in order, with a matching count and a cross-check against API prompt totals wherever Strata supplies them. A changed log, incomplete response, or mismatch leaves the engine fields unavailable and the command returns a nonzero status. The JSON still preserves the verification result and client-side timing. Run the fixture with the engine to itself because unrelated requests can add entries to the same log.

### Compact local verification pilot

This paired benchmark gives the full and compact reviewers the same completed repair, changed route, missing audit value, and unsupported preview claim. It freezes the extracted requirements and gives both formats one explicit coverage retry if a full-format reply omits a verdict or otherwise fails coverage. The retry names every required ID. Its time counts in the comparison. Requirement extraction and the full repair turn are outside these timings.

With the same model loaded at **256K**, let other Strata requests finish and run the following in PowerShell.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
python -I -B .\research\evaluate_local.py --only long_session_benchmark --only release_evaluation
$report = Join-Path $env:TEMP ("alter-verification-coverage-" + [guid]::NewGuid().ToString("N") + ".json")
python -I -B .\research\benchmark_code_verification.py --context 256k --pairs 3 --output $report
$report
```

Each format should show **12/12 verified** and **12/12 engine matched**. A valid verdict covers each requirement once, accepts the correct repair, and identifies the seeded issue in each changed case. Compare **Median verification s**, **Median generation s**, **Full-format fallbacks**, and **Coverage retries**. An incomplete verdict after the retry keeps the comparison unverified and the report retains the returned statuses and missing IDs. Lower generation time and lower wall time with full verification are required to report a speedup.

The benchmark explicitly selects each format and works with the default Code setting. To try the compact format in Code after evaluating it, set `ALTER_CODE_COMPACT_VERIFICATION=on` in the Alter host environment and restart the host. An incomplete or malformed compact reply uses the full format for that check. To restore the full format for all checks, set the variable to `off` and restart the host.

The [compact verification UI test](CODE_VERIFICATION_UI_TEST.md) uses six identical-in-pair projects for three interactive Code tasks and records the verification and request timings from Analytics.

## P03 Code inference scheduling on Windows

The Code scheduling pilot gives the most recently submitted Code session priority at the next local model-call boundary. It uses one shared inference slot for Code replies, compaction, and synchronous local request checks. The oldest waiting call gets the slot once it has waited 30 seconds and the slot becomes free. Stop can remove a waiting turn. The Tasks panel shows when a session is waiting for Qwen, and Analytics reports the Code inference queue time separately from the computer-tool queue.

Use your usual Qwen build at **256K** and wait for other requests to finish. This comparison places a background turn and then a foreground turn at the same occupied slot boundary. Both turns run real Code streaming calls after that slot opens. FIFO and foreground priority use the same one-slot limit. The harness checks dispatch order and both answers. It alternates variant order across pairs and reports the wait to the first Code output at the host.

```powershell
git pull --ff-only origin main
python .\research\evaluate_local.py --only code_scheduling --only long_session_benchmark --only metrics
$report = Join-Path $env:TEMP ("alter-p03-" + [guid]::NewGuid().ToString("N") + ".json")
python -I -B .\research\benchmark_code_scheduling.py --context 256k --pairs 2 --output $report
```

Check **Verified** for both rows. Then compare **Foreground first output s** and **Foreground queue s**, along with **Background queue s**. This is a controlled test of priority at a call boundary. It uses short prompts with the model loaded at 256K. An already-dispatched turn keeps its slot until it finishes.

The host pilot is opt-in. To try it in the app, set `$env:ALTER_CODE_SCHEDULING = 'priority'` in PowerShell and run `.\sync.ps1 -Full` to restart the Switcher and host with that setting. Submit work in one Code session, switch to a second session, and send a new request. Open **Tasks** to see the active and queued sessions. Set `$env:ALTER_CODE_SCHEDULING = 'off'` and restart the same way to return to ordinary dispatch.

## P04 Code memory backpressure on Windows

The memory guard is an opt-in addition to P03 foreground priority. When a background Code turn is queued, Alter samples Strata's system RAM and GPU memory. The default pilot holds background admission at **90% RAM** or **97% VRAM** and releases the corresponding hold at **85% RAM** or **94% VRAM**. Separate thresholds prevent oscillation around a single boundary. Foreground Code turns remain eligible, and already-running model calls finish. A persistent hold remains visible in **Tasks** until memory recovers or the turn is stopped. Missing or stale readings fall back to the one-slot P03 policy.

Keep the same Qwen build loaded at **256K** and let other model requests finish. Compare P03 priority with the guard off and on:

```powershell
git pull --ff-only origin main
python .\research\evaluate_local.py --only code_scheduling --only metrics
$report = Join-Path $env:TEMP ("alter-p04-" + [guid]::NewGuid().ToString("N") + ".json")
python -I -B .\research\benchmark_code_scheduling.py --context 256k --pairs 2 --memory-test --output $report
```

The timing comparison simulates the memory-pressure signal and runs real Qwen Code requests. With the guard enabled, the foreground answer finishes before the simulated recovery releases the background turn. **Verified** covers both answers, dispatch order, and whether the hold was applied. Compare **Foreground first output s**, **Background memory wait s**, and the sampled peak RAM and VRAM. The peak columns use live Strata readings. Actual latency and memory relief under naturally high memory usage require an app workload that reaches the thresholds.

To try the live policy in the app, set both variables and restart the Switcher and host:

```powershell
$env:ALTER_CODE_SCHEDULING = 'priority'
$env:ALTER_CODE_MEMORY_GUARD = 'on'
.\sync.ps1 -Full
```

Open **Tasks** to see the current hold reason. **Analytics** records time spent held for memory within each Code queue wait. Set `$env:ALTER_CODE_MEMORY_GUARD = 'off'` and restart the same way to return to P03 priority alone. The guard uses the selected model, context window, and vision settings.

## Chat mockup design benchmark with Strata

Finish any active Alter work. Open PowerShell and update both checkouts and the running host with the regular sync command.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\sync.ps1
```

Install the optional mockup browser once using a separate environment for the benchmark and Chat review. Keep it at this path so the terminal host can find it.

```powershell
$mockupEnv = Join-Path $env:LOCALAPPDATA 'Alter\mockup-browser'
python -m venv $mockupEnv
$mockupPython = Join-Path $mockupEnv 'Scripts\python.exe'
& $mockupPython -m pip install 'playwright==1.56.0'
& $mockupPython -m playwright install chromium
```

In Switcher, load **Strata → Qwen4-35B-A3B Compact → 256K → Auto**. Verify the model and context. The launch log or Switcher is the source for your drafting setting.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8080/health' | Select-Object loaded, model, max_context
$out = Join-Path $env:TEMP ('alter-mockups-' + [guid]::NewGuid().ToString('N'))
& $mockupPython -I -B .\research\benchmark_chat_mockups.py --base http://127.0.0.1:8080 --context 262144 --trials 3 --output $out
Invoke-Item $out
```

The runner uses the same project-picker task, settings, and per-trial seed across the three approaches. It rotates their order. **Baseline** gets the preview tool, **guided** also gets the design rules and the picker reference, and **reviewed** also gets browser feedback and one revision if checks fail. The runner calls Strata locally and emulates the preview tool exchange, so unrelated Chat history and tools do not vary between arms. It writes each prompt result as HTML and captures a desktop and phone screenshot for the first draft and any revision. The screenshots show the initial screen state. `results.json` records checks, token usage when reported, timings, and any failures. For a design review, score each final screenshot from 1 to 5 for hierarchy, readability and consistency. Check whether **Open project** is easy to find and whether long paths stay readable on a phone. The automated checks cover horizontal layout, script errors, labels, filtering, selection and opening. They do not score visual appeal.

For a live Chat check, refresh the Alter page and ask **Create an interactive project picker mockup with Recent projects, Browse folders, and Clone from GitHub. Make it fit a phone and show it in Preview.** In Model Visualiser, capture payloads before sending and inspect `show_page`. Its first call should use `review: true` and the tool result should show the 1366px and 390px checks or state why review was unavailable.
