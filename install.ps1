# install.ps1 - sets up Alter on top of an installed Strata (Windows).
#
#   powershell -ExecutionPolicy Bypass -File .\install.ps1                 # everything, with defaults
#   .\install.ps1 -StrataData D:\Strata -ModelRoots D:\Strata\models        # if Strata's data folder is elsewhere
#   .\install.ps1 -NoAutostart                                              # do not register the sign-in task
#
# What it does (each step can be run again safely):
#   1. finds Strata (its install in %LOCALAPPDATA%\Strata and its data folder) and a Python 3.10+ with pip;
#   2. writes alter.json (machine-specific paths; never committed);
#   3. installs the host's Python libraries into shell-tool\pylib, built for the Python that runs the host
#      (the Anthropic SDK for the Claude API provider, cryptography for push notifications);
#   4. adds Alter's page add-ons to Strata's chat page, and Alter's tools (terminal, skills, web search) and
#      settings to every Strata model config (turbo.py - the same check the switcher repeats every minute);
#   5. registers "Alter switcher" to start at sign-in, starts it, and opens Alter.
param(
    [string]$StrataData = '',
    [string[]]$ModelRoots = @(),
    [string]$Python = '',
    [switch]$NoAutostart,
    [switch]$NoOpen
)
$ErrorActionPreference = 'Stop'
$alter = $PSScriptRoot
function Say($t) { Write-Host "  $t" }
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

Step 'Finding Strata'
$strataHome = Join-Path $env:LOCALAPPDATA 'Strata'
$web = Get-ChildItem (Join-Path $strataHome 'components\control') -Directory -ErrorAction SilentlyContinue |
    Where-Object { Test-Path (Join-Path $_.FullName 'serve\web\index.html') }
if (-not $web) {
    Write-Host "Strata is not installed (no $strataHome\components\control\<version>\serve\web)." -ForegroundColor Red
    Write-Host 'Install it first: https://github.com/Niko1221/Strata  - then run a model once, and run this again.'
    exit 1
}
Say "Strata Control: $($web.Name -join ', ')"
if (-not $StrataData) {
    foreach ($c in @($alter, $strataHome, (Join-Path $strataHome 'Strata-data'))) {
        if (Test-Path (Join-Path $c 'terminal\current\bin\strata.cmd')) { $StrataData = $c; break }
    }
    if (-not $StrataData) { $StrataData = $strataHome }
}
Say "Strata data folder: $StrataData"
if (-not $ModelRoots.Count) { $ModelRoots = @(Join-Path $StrataData 'models') }
Say "Model folders: $($ModelRoots -join ', ')"
$hostPy = Join-Path $StrataData 'terminal\current\python\python.exe'
if (-not (Test-Path $hostPy)) { $hostPy = $null }

Step 'Finding Python'
if (-not $Python) {
    foreach ($cand in @('python', 'py')) {
        $c = Get-Command $cand -ErrorAction SilentlyContinue
        if ($c) {
            $v = & $c.Source -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($v -and [version]$v -ge [version]'3.10') { $Python = (& $c.Source -c 'import sys; print(sys.executable)'); break }
        }
    }
}
if (-not $Python) {
    Write-Host 'No Python 3.10 or newer found. Install it from https://www.python.org/downloads/ (tick "Add to PATH") and run this again.' -ForegroundColor Red
    exit 1
}
Say "Python for Alter's tool servers: $Python"
& $Python -m pip --version *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "pip is missing in $Python (run: $Python -m ensurepip)" -ForegroundColor Red; exit 1 }
if (-not $hostPy) { $hostPy = $Python }
$hostVer = & $hostPy -c "import sys; print('%d.%d' % sys.version_info[:2])"
Say "Python that runs the host: $hostPy ($hostVer)"

Step 'Writing alter.json'
$cfgPath = Join-Path $alter 'alter.json'
$cfg = [ordered]@{ python = $Python; strata_data = $StrataData; strata_home = '%LOCALAPPDATA%\Strata'; model_roots = $ModelRoots }
if (Test-Path $cfgPath) { Say 'alter.json exists: kept as it is (delete it to write a new one).' }
else { $cfg | ConvertTo-Json | Set-Content -Path $cfgPath -Encoding UTF8; Say "wrote $cfgPath" }

Step 'Installing the host libraries'
$pylib = Join-Path $alter 'shell-tool\pylib'
$req = Join-Path $alter 'requirements-host.txt'
& $Python -m pip install --disable-pip-version-check --quiet --upgrade --target $pylib --python-version $hostVer `
    --platform win_amd64 --only-binary=:all: -r $req
if ($LASTEXITCODE -ne 0) { Write-Host 'pip could not install the host libraries (see above). Alter still works without them, except the Claude API provider and push notifications.' -ForegroundColor Yellow }
else { Say "installed into $pylib" }

Step 'Adding Alter to Strata (page add-ons, tools, settings)'
& $Python -I (Join-Path $alter 'ui-patch\apply_ui_patch.py')
& $Python -I (Join-Path $alter 'turbo\turbo.py') | Out-Null
Say 'done (a running model picks up the new tools at its next load)'

if (-not $NoAutostart) {
    Step 'Starting Alter at sign-in'
    & (Join-Path $alter 'switcher\install-autostart.ps1')
}

Step 'Starting'
& (Join-Path $alter 'switcher\open.ps1') -NoOpen
if (-not $NoOpen) { Start-Process 'http://127.0.0.1:8080' }
Write-Host "`nAlter is set up. Chat: http://127.0.0.1:8080   Models: http://127.0.0.1:8091" -ForegroundColor Green
Write-Host 'Next: add a frontier key (the ◍ Frontier panel), connectors and skills (⊕), and your phone (📱 Devices). See docs\SETUP.md.'
