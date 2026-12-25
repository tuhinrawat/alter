# sync.ps1 - update both Alter checkouts, refresh the page and start a new terminal host.
# .\sync.ps1          pull, patch, restart the terminal host
# .\sync.ps1 -Full    also restart the model switcher
# .\sync.ps1 -Status  report versions and host PID

param([switch]$Full, [switch]$Status)

$ErrorActionPreference = 'Stop'
$ALTER = $PSScriptRoot
$STRATA = 'F:\Strata'
$hostBase = 'http://127.0.0.1:8092'
$stateFile = Join-Path $STRATA 'alter.json'
$switcherPort = 8091
if (Test-Path $stateFile) {
    $config = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    if ($config.switcher_port) { $switcherPort = [int]$config.switcher_port }
}
$switcherBase = "http://127.0.0.1:$switcherPort"
$pageBase = 'http://127.0.0.1:8080'

function Invoke-Git {
    param([string]$Repo, [string]$Arguments)
    # Keep Git's progress on stdout so Windows PowerShell does not treat it as a terminating error.
    $output = cmd.exe /d /c ('git -C "{0}" {1} 2>&1' -f $Repo, $Arguments)
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw ("Git {0} failed in {1} (exit {2}). {3}" -f $Arguments, $Repo, $code, ($output -join ' ')) }
    $output
}

function Show-Checkout {
    param([string]$Repo)
    $head = Invoke-Git $Repo 'rev-parse --short HEAD'
    $changed = @(Invoke-Git $Repo 'status --porcelain').Count
    '{0,-8} {1}  {2} changed' -f (Split-Path $Repo -Leaf), $head, $changed
}

function Get-HostHealth {
    try {
        $health = Invoke-RestMethod "$hostBase/health" -TimeoutSec 3
        if ($health.ok -and $health.pid -gt 0) { $health }
    } catch { return $null }
}

function Stop-AlterProcess {
    param([int]$ProcessId, [string]$ExpectedScript)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId"
    if (-not $process) { return }
    if (-not $process.CommandLine -or $process.CommandLine -notmatch $ExpectedScript) {
        throw "PID $ProcessId is not running $ExpectedScript. Check which process owns the Alter port."
    }
    $output = cmd.exe /d /c "taskkill /PID $ProcessId /T /F 2>&1"
    if ($LASTEXITCODE -ne 0 -and (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)) {
        throw ($output -join ' ')
    }
}

function Assert-ServedAddons {
    param([string]$Page, [string]$AssetBase)
    $linked = 'richtext.css', 'richtext-header.js', 'richtext-live.js', 'richtext-sidebar.js', 'richtext-themes.js', 'richtext-code.js', 'richtext-sync.js', 'richtext-replies.js', 'richtext-composer.js', 'richtext-context.js', 'richtext-analytics.js', 'richtext-chapters.js', 'richtext-model-visualiser.js'
    $lazy = 'rt-mermaid.min.js', 'rt-echarts.min.js', 'rt-hljs.min.js'
    foreach ($name in ($linked + $lazy)) {
        if ($name -in $linked) {
            if ($name.EndsWith('.css')) {
                $tag = '<link\b[^>]*\bhref=["'']/?(?:web/){0}(?:\?[^"'']*)?["'']' -f [regex]::Escape($name)
            } else {
                $tag = '<script\b[^>]*\bsrc=["'']/?(?:web/){0}(?:\?[^"'']*)?["'']' -f [regex]::Escape($name)
            }
            $count = [regex]::Matches($Page, $tag, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase).Count
            if ($count -ne 1) { throw "The Strata page uses $name $count times. Expected one asset tag." }
        }
        $relative = if ($name -in $lazy) { "vendor\$name" } else { $name }
        $source = Join-Path $STRATA "ui-patch\$relative"
        $download = [IO.Path]::GetTempFileName()
        try {
            Invoke-WebRequest "$AssetBase/web/$name" -Headers @{'Cache-Control' = 'no-cache'} -UseBasicParsing -OutFile $download -TimeoutSec 8
            if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $download).Hash) {
                throw "Strata served an old or different $name. Reapply the page patch for the active Strata installation."
            }
        } finally { Remove-Item -LiteralPath $download -Force }
    }
}

if ($Status) {
    Show-Checkout $ALTER
    Show-Checkout $STRATA
    $health = Get-HostHealth
    "Terminal host PID: $($health.pid)"
    "Full Code context meter: $($health.code_context_budget -eq $true)"
    return
}

Write-Host '== pulling ==' -ForegroundColor Cyan
Invoke-Git $ALTER 'pull --ff-only origin main'
Invoke-Git $STRATA 'pull --ff-only origin main'
$sourceHead = Invoke-Git $ALTER 'rev-parse HEAD'
$installedHead = Invoke-Git $STRATA 'rev-parse HEAD'
Show-Checkout $ALTER
Show-Checkout $STRATA
if ($sourceHead -ne $installedHead) {
    throw "The Alter and Strata checkouts are on different commits ($sourceHead and $installedHead). Resolve this before restarting."
}

$pylib = Join-Path $STRATA 'shell-tool\pylib'
if (-not (Test-Path (Join-Path $pylib 'yaml\__init__.py'))) {
    Write-Host '== installing the project configuration reader ==' -ForegroundColor Cyan
    try {
        . (Join-Path $STRATA 'switcher\alter-python.ps1')
        $hostPython = Get-AlterPython
        if (-not $hostPython) { throw 'Alter host Python was not found.' }
        $hostVersion = & $hostPython -I -c "import sys; print('%d.%d' % sys.version_info[:2])"
        if ($LASTEXITCODE -ne 0) { throw 'Could not read the host Python version.' }
        $pipPython = if ($config -and $config.python) { [Environment]::ExpandEnvironmentVariables($config.python) } else { 'python' }
        $yamlLine = Select-String -LiteralPath (Join-Path $STRATA 'requirements-host.txt') -Pattern '^PyYAML' | Select-Object -First 1
        $yamlRequirement = ($yamlLine.Line -split '#', 2)[0].Trim()
        & $pipPython -m pip install --disable-pip-version-check --no-deps --target $pylib --python-version $hostVersion `
            --platform win_amd64 --only-binary=:all: $yamlRequirement
        if ($LASTEXITCODE -ne 0) { throw 'pip could not install PyYAML.' }
    } catch {
        Write-Warning "Run & Test can still list basic Compose commands and mise tasks. YAML details are unavailable: $_"
    }
}

Write-Host '== page add-ons ==' -ForegroundColor Cyan
& python -I "$STRATA\ui-patch\apply_ui_patch.py"
if ($LASTEXITCODE -ne 0) { throw 'The Strata page patch failed.' }

$oldHostPid = [int]((Get-HostHealth).pid)
if ($Full) {
    Write-Host '== restarting the model switcher ==' -ForegroundColor Cyan
    $switcherPid = Get-NetTCPConnection -LocalPort $switcherPort -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty OwningProcess
    if ($switcherPid) { Stop-AlterProcess $switcherPid 'switcher\.py(?:["\s]|$)' }
}
Write-Host '== restarting the terminal host ==' -ForegroundColor Cyan
if ($oldHostPid) { Stop-AlterProcess $oldHostPid 'terminal_host\.py(?:["\s]|$)' }
if ($Full) {
    & (Join-Path $STRATA 'switcher\open.ps1') -NoModel -NoOpen
    if (-not $?) { throw 'The model switcher failed to start.' }
}
$start = Invoke-RestMethod "$switcherBase/api/terminal" -Method Post -Headers @{
    'X-Strata-Switcher' = '1'
    'Origin' = $switcherBase
} -TimeoutSec 45
if (-not $start.ok) { throw "The switcher could not start the terminal host. $($start.error)" }
$health = Get-HostHealth
$newHostPid = [int]$health.pid
if (-not $newHostPid -or $newHostPid -eq $oldHostPid) {
    throw "The terminal host did not restart. Previous PID $oldHostPid, current PID $newHostPid."
}
if (-not $health.code_context_budget) {
    throw "Terminal host PID $newHostPid does not support the full Code context meter."
}
$hostProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$newHostPid"
$expectedHost = [regex]::Escape((Join-Path $STRATA 'shell-tool\terminal_host.py'))
if (-not $hostProcess.CommandLine -or $hostProcess.CommandLine -notmatch $expectedHost) {
    throw "Terminal host PID $newHostPid is not running from $STRATA. Restart the configured switcher with .\sync.ps1 -Full."
}

Write-Host '== verify ==' -ForegroundColor Cyan
$workspaceBase = "$switcherBase/alter"
try {
    $workspace = (Invoke-WebRequest "$workspaceBase/" -UseBasicParsing -TimeoutSec 12).Content
} catch {
    throw 'The Alter workspace did not load through Switcher. Run sync.ps1 -Full to reload the workspace server.'
}
Assert-ServedAddons $workspace $workspaceBase
'Switcher is serving the updated Alter workspace.'

"Terminal host PID: $newHostPid (previous: $oldHostPid)"
"Full Code context meter: $($health.code_context_budget -eq $true)"
$page = try { (Invoke-WebRequest "$pageBase/" -UseBasicParsing -TimeoutSec 8).Content } catch { $null }
if ($null -ne $page) {
    Assert-ServedAddons $page $pageBase
    'Strata is serving the updated Code, context, Analytics, chapter export, and Model Visualiser files.'
} else {
    'Strata page is down. Start the model, then refresh Alter.'
}
