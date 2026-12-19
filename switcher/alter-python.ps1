# Get-AlterPython: the Python that runs the switcher - Strata's bundled one (in Strata's data folder, from alter.json),
# else your own. Dot-source it:  . .\alter-python.ps1
function Get-AlterPython([switch]$Windowless) {
    $alter = Split-Path $PSScriptRoot -Parent
    $exe = $(if ($Windowless) { 'pythonw.exe' } else { 'python.exe' })
    $dirs = @()
    $cfg = Join-Path $alter 'alter.json'
    if (Test-Path $cfg) {
        $j = Get-Content $cfg -Raw | ConvertFrom-Json
        if ($j.strata_data) { $dirs += [Environment]::ExpandEnvironmentVariables($j.strata_data) }
    }
    $dirs += $alter, (Join-Path $env:LOCALAPPDATA 'Strata')
    foreach ($d in $dirs) {
        $p = Join-Path $d "terminal\current\python\$exe"
        if (Test-Path $p) { return $p }
    }
    $c = Get-Command $exe -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    return $null
}
