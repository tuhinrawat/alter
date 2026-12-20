# bin_restore.ps1 - puts files Alter recycled back where they were. -In: a JSON list of their old paths. -Out: the ones put back.
# Only items whose old place is in the list are touched, the newest if there are several; the rest of the Recycle Bin is left alone.
param([Parameter(Mandatory = $true)][string]$In, [Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
$list = ConvertFrom-Json ([IO.File]::ReadAllText($In)); $want = @($list); $back = New-Object System.Collections.Generic.List[string]
$bin = (New-Object -ComObject Shell.Application).NameSpace(10)
$best = @{}
foreach ($i in @($bin.Items())) {
    $from = [string]$i.ExtendedProperty('System.Recycle.DeletedFrom'); if (-not $from) { continue }
    $leaf = [string]$i.ExtendedProperty('System.ItemNameDisplay'); if (-not $leaf) { $leaf = [string]$i.Name }
    foreach ($p in $want) {
        # the display name can lack the ending when Windows hides endings
        if ([IO.Path]::GetDirectoryName($p) -ne $from.TrimEnd('\')) { continue }
        if ($leaf -ne [IO.Path]::GetFileName($p) -and $leaf -ne [IO.Path]::GetFileNameWithoutExtension($p)) { continue }
        if ([IO.Path]::GetExtension($p) -ne [IO.Path]::GetExtension([string]$i.Path) -and -not $i.IsFolder) { continue }
        $at = $i.ExtendedProperty('System.Recycle.DateDeleted')
        if (-not $best.ContainsKey($p) -or $at -gt $best[$p].At) { $best[$p] = @{ Item = $i; At = $at } }
    }
}
foreach ($p in $want) {
    if (-not $best.ContainsKey($p) -or (Test-Path -LiteralPath $p)) { continue }
    $dir = [IO.Path]::GetDirectoryName($p); if (-not (Test-Path -LiteralPath $dir)) { [void][IO.Directory]::CreateDirectory($dir) }
    $best[$p].Item.InvokeVerb('undelete')
    $t = [Diagnostics.Stopwatch]::StartNew(); while (-not (Test-Path -LiteralPath $p) -and $t.ElapsedMilliseconds -lt 5000) { Start-Sleep -Milliseconds 40 }
    if (Test-Path -LiteralPath $p) { $back.Add($p) }
}
[IO.File]::WriteAllText($Out, (ConvertTo-Json -InputObject @($back) -Compress), (New-Object Text.UTF8Encoding $false))
