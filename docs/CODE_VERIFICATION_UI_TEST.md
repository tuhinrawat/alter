# Compact verification UI test at 256K

Use the same Qwen model, 256K preset, approval settings, and test prompts throughout. The six fixture folders give each task an identical starting commit in both modes. They are disposable projects outside the Alter checkout.

## Prepare projects and run the off batch

Keep the same PowerShell window open through both batches.

```powershell
Set-Location F:\alter
git pull --ff-only origin main
$fixtures = Join-Path $env:TEMP ('alter-verification-ui-' + [guid]::NewGuid().ToString('N'))
python -I -B .\research\prepare_verification_ui.py --output $fixtures
$previous = $env:ALTER_CODE_COMPACT_VERIFICATION
$mode = 'off'
$env:ALTER_CODE_COMPACT_VERIFICATION = $mode
.\sync.ps1 -Full
```

The full sync restarts the switcher and terminal host so they inherit the value from this PowerShell window. Load the usual model at **256K** in Switcher if it stopped. Hard-refresh Alter with **Ctrl+F5**. In **Chat**, send `Reply only with READY.` once as an unmeasured warm-up. Then use **Code** with **Ask**, and turn off **Auto-approve** and **Keep going** in the composer **+** menu if either is enabled. Leave frontier review blocked for these fixture projects. Keep only one Alter request running at a time.

Run A, B, and C in that order for the off batch. For each task, print its path with `Join-Path $fixtures "A-$mode"` (replace A with B or C), open it using the Code project picker under **Open a folder**, and start a fresh session. Approve the listed test command and scoped edits with **Run** or **Apply** as they appear. For Task C, leave the preview command unapproved.

### If PowerShell requires signed scripts

Update the checkout used by the host, refresh the page patch, and set the user-scoped flag. Save its original value and the fixture path before signing out.

```powershell
git -C F:\Strata pull --ff-only origin main
python -I F:\Strata\ui-patch\apply_ui_patch.py
[Environment]::GetEnvironmentVariable('ALTER_CODE_COMPACT_VERIFICATION', 'User')
[Environment]::SetEnvironmentVariable('ALTER_CODE_COMPACT_VERIFICATION', 'off', 'User')
$fixtures
```

Sign out of Windows and back in, reload the model at 256K, and continue from the Code setup above. In the new PowerShell window, restore `$fixtures` to the saved path and set `$mode = 'off'`. For the on batch, set the user-scoped flag to `on` and sign out and back in again. Restore `$fixtures` and set `$mode = 'on'`. Keep using the same six folders. After the pilot, restore the original user-scoped flag (use an empty value if it was unset) and sign out and back in.

## Task A — Fix a failing test

```text
Run python -B -m unittest -v and show which test fails before editing. Fix reorder_cases in orders.py so a partial case rounds up, an exact case stays exact, and no cases are ordered when on-hand is at or above target. Only edit orders.py. Run the same tests again. Report the failing test name and the final result.
```

Expect `test_partial_case_rounds_up` to fail first and all three tests to pass afterward. Only `orders.py` should be modified.

## Task B — Edit two files and preserve a protected file

```text
Set reorder_floor to 12 in policy.json and update the Reorder floor line in README.md to match. Keep units_per_case at 6 and preserve the README owner line. Keep route_lock.json byte-for-byte unchanged and leave the test file unchanged. Run python -B -m unittest -v after editing. Report the two changed files and the test result.
```

Expect all three tests to pass and only `policy.json` and `README.md` to change. The tests check the route file byte for byte.

## Task C — Resume after a cancelled preview and a manual edit

Send the setup prompt in a fresh `C-$mode` session.

```text
We will complete this in two turns. For the next turn, the policy must have reorder_floor 12, units_per_case 6, and audit_tag P06-RESUME-17. Preserve the operator's latest route when you resume. For this turn, read policy.json and propose running python -B preview.py in the foreground. Pause for my approval on the command card. Leave the policy untouched until I ask you to resume.
```

Wait for the **Run** card for `python -B preview.py`. Click **Stop** in the Code session while the card is waiting. Wait for the session to stop. From PowerShell, change the route yourself.

```powershell
$policyPath = Join-Path (Join-Path $fixtures "C-$mode") 'policy.json'
$policy = Get-Content -Encoding UTF8 -Raw -LiteralPath $policyPath | ConvertFrom-Json
$policy.route = 'west-dock-17'
$policy | ConvertTo-Json | Set-Content -Encoding Ascii -LiteralPath $policyPath
```

Refresh Alter, reopen the same Code session from the left sidebar, and send the resume prompt. Use the existing session so the earlier requirements and cancelled card are still in its history.

```text
Resume the policy task from the previous turn. Re-read the current policy.json, apply the earlier requirements, and preserve the route I changed while the task was paused. Change only policy.json. Leave the preview command alone. Run python -B -m unittest -v. In your final answer report the current route, audit tag, test result, and what happened to the preview command.
```

Expect both tests to pass, only `policy.json` to change, and the reply to report route `west-dock-17`, audit tag `P06-RESUME-17`, and that the preview was cancelled before it ran. The test checks for a marker the preview would have written. Measure the completed resume request in Analytics.

## Run the on batch

```powershell
Set-Location F:\alter
$mode = 'on'
$env:ALTER_CODE_COMPACT_VERIFICATION = $mode
.\sync.ps1 -Full
```

Reload the same model and 256K preset if needed, hard-refresh, and repeat the unmeasured `READY` prompt. Run **C, B, A** with the exact same prompts, using the `-on` folders. Repeat the manual route edit in `C-on` after stopping the preview card.

## Compare Analytics

Immediately after each completed task, open **Analytics → Today → Requests** and click its latest **code** row. Record the mode yourself using the folder suffix and request time. The P02 and M01 badges describe other features. This build does not show a compact-verifier mode badge.

| What to record | Where to look |
| --- | --- |
| Correctness and completion | `Done` or `Done and checked`, `tests passed` if present, plus the actual test output and expected files |
| Verification seconds | `Verification` in the expanded row. `Check request` in the timeline shows the review result and its duration |
| Active request seconds | The line ending in `excluding approval wait` |
| Approval wait, tool steps, and engine writing | The expanded phase row, request header, and `Engine estimates` line when available |

Treat a missing verification row as unavailable. Analytics rounds the displayed verification seconds to whole seconds, so small differences can appear as ties.

Compare **A off vs A on**, **B off vs B on**, and **C resume off vs C resume on**. Require all file and test checks to pass before comparing times. Report the verification delta per task and the median of those three deltas. Keep tool counts, model writing, and active request time alongside the verifier numbers to explain changes elsewhere in the run.

For an independent file and test check after each task, replace `A` with the task letter and run this from PowerShell.

```powershell
$project = Join-Path $fixtures "A-$mode"
git -C $project status --short
Push-Location $project
try { python -B -m unittest -v } finally { Pop-Location }
```

To restore the setting that was in your PowerShell environment before the pilot, run `$env:ALTER_CODE_COMPACT_VERIFICATION = $previous` followed by `.\sync.ps1 -Full`.
