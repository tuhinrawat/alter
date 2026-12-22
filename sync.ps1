# sync.ps1 - bring the running copy up to date after a change, in one command.
#
#   F:\alter   the checkout to edit and commit in (11 MB of code)
#   F:\Strata  the configured install: same repo, plus alter.json, 440 GB of models, chats and projects
#
# Git is the only channel between them - never copy files across. This script does the three things a pull cannot:
#   1. fast-forward both checkouts
#   2. re-apply the page add-ons (Strata's own update removes them; turbo also does this every 60 s)
#   3. restart the processes, because a running program keeps the code it loaded at start
#
#   .\sync.ps1            pull, patch, restart the terminal host
#   .\sync.ps1 -Full      also restart the model switcher (only after changing switcher\ or turbo\)
#   .\sync.ps1 -Status    just report, change nothing

param([switch]$Full, [switch]$Status)

$ErrorActionPreference = "Stop"

$ALTER = "F:\alter"
$STRATA = "F:\Strata"
$WEB = Join-Path $env:LOCALAPPDATA "Strata\components\control\0.1.84\serve\web"

# git writes its progress to stderr, which PowerShell turns into a terminating error under $ErrorActionPreference = Stop.
# Run it through cmd so stderr stays ordinary text.
function G { param($repo, $rest) cmd /c "git -C `"$repo`" $rest 2>nul" }

function Head($path) {
    $h = (cmd /c "git -C `"$path`" rev-parse --short HEAD 2>nul")
    $n = ((cmd /c "git -C `"$path`" status --porcelain 2>nul") | Measure-Object).Count
    "{0,-8} {1}  {2} changed" -f (Split-Path $path -Leaf), $h, $n
}

function Host-Up {
    try { (Invoke-WebRequest "http://127.0.0.1:8092/health" -UseBasicParsing -TimeoutSec 4).StatusCode -eq 200 } catch { $false }
}

if ($Status) {
    Head $ALTER; Head $STRATA
    "terminal host up:  $(Host-Up)"
    "switcher on disk:  $((Get-Item "$STRATA\switcher\switcher.py").LastWriteTime)"
    "switcher running:  $((Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*switcher.py*' } | Select-Object -First 1).CreationDate)"
    return
}

# 1. code
Write-Host "== pulling ==" -ForegroundColor Cyan
G $ALTER "pull --ff-only origin main"
G $STRATA "pull --ff-only origin main"
Head $ALTER; Head $STRATA

# 2. page add-ons: the script says "updated files" even when it copied nothing, so check the bytes
Write-Host "== page add-ons ==" -ForegroundColor Cyan
& python -I "$ALTER\ui-patch\apply_ui_patch.py"
$tags = (Select-String -Path "$WEB\index.html" -Pattern 'richtext-([a-z-]+)\.js' -AllMatches).Matches.Groups |
        Where-Object { $_.Name -eq 1 } | Group-Object Value | Where-Object Count -gt 1
if ($tags) { Write-Warning "index.html has duplicated script tags: $($_.Count) - fix it by hand, apply() will not" }

# 3. processes: a running program never sees a pull
Write-Host "== restarting the terminal host ==" -ForegroundColor Cyan
if (Host-Up) {
    # the switcher owns the host and spawns a replacement the moment 8092 frees up, so ask it, don't taskkill
    Invoke-WebRequest "http://127.0.0.1:8091/api/terminal" -Method POST `
        -Headers @{"X-Strata-Switcher" = "1"; "Origin" = "http://127.0.0.1:8091"} -UseBasicParsing -TimeoutSec 60 | Out-Null
}
$old = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*terminal_host.py*' } | Select-Object -First 1
if ($old) { taskkill /PID $old.ProcessId /T /F 2>$null | Out-Null }
Start-Sleep -Seconds 2
$ok = $false
for ($i = 0; $i -lt 60; $i++) { Start-Sleep -Milliseconds 500; if (Host-Up) { $ok = $true; break } }
if (-not $ok) { Write-Error "the terminal host did not come back; see $STRATA\shell-tool\shell-tool.log" }

if ($Full) {
    Write-Host "== restarting the model switcher ==" -ForegroundColor Cyan
    $sw = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*switcher.py*' } | Select-Object -First 1
    if ($sw) { taskkill /PID $sw.ProcessId /T /F 2>$null | Out-Null }
    Start-Sleep -Seconds 2
    Start-Process -FilePath "$STRATA\terminal\current\python\pythonw.exe" -ArgumentList "`"$STRATA\switcher\switcher.py`"" `
        -WorkingDirectory "$STRATA\switcher" -WindowStyle Hidden
}

Write-Host "== verify ==" -ForegroundColor Cyan
"terminal host:  $(Host-Up)"
$page = try { (Invoke-WebRequest "http://127.0.0.1:8080/" -UseBasicParsing -TimeoutSec 8).StatusCode } catch { "down" }
"strata page:    $page"
Head $ALTER; Head $STRATA