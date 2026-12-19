# Starts the switcher if it is not running, starts the last-used model if no model is serving, and opens the page.
# Add -NoOpen to skip the browser, -NoModel to skip starting a model.
param([switch]$NoOpen, [switch]$NoModel)
$alter = Split-Path $PSScriptRoot -Parent
$port = 8091
$cfg = Join-Path $alter 'alter.json'
if (Test-Path $cfg) { $j = Get-Content $cfg -Raw | ConvertFrom-Json; if ($j.switcher_port) { $port = [int]$j.switcher_port } }
$base = "http://127.0.0.1:$port"
. (Join-Path $PSScriptRoot 'alter-python.ps1')

function Get-SwitcherStatus {
    try { Invoke-RestMethod "$base/api/status" -TimeoutSec 3 } catch { $null }
}

$s = Get-SwitcherStatus
if (-not $s) {
    $py = Get-AlterPython -Windowless
    $switcher = Join-Path $alter 'switcher\switcher.py'
    Start-Process -FilePath $py -ArgumentList "`"$switcher`"" -WindowStyle Hidden
    for ($i = 0; $i -lt 20 -and -not $s; $i++) { Start-Sleep -Milliseconds 250; $s = Get-SwitcherStatus }
    if (-not $s) { Write-Host "The switcher did not start. Try: $(Get-AlterPython) `"$switcher`""; exit 1 }
}

if (-not $NoModel -and -not $s.server.up -and -not $s.job.busy) {
    try {
        $r = Invoke-RestMethod "$base/api/start" -Method Post -Body '{}' -ContentType 'application/json' -Headers @{ 'X-Strata-Switcher' = '1' } -TimeoutSec 5
        Write-Host "Starting $($r.target): ready in about 1.5 minutes. Progress is on the page."
    } catch { Write-Host "Could not start the model: $($_.Exception.Message)" }
} elseif ($s.server.up) {
    Write-Host "Already running: $($s.server.model), $($s.server.context) token context."
}

if (-not $NoOpen) { Start-Process $base }
