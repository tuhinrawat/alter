# Registers "Alter switcher" in Task Scheduler: at your sign-in it starts the model switcher page (http://127.0.0.1:8090),
# which also starts and repairs Alter's terminal / Code mode host and keeps the page add-ons in place.
# Only the switcher starts, not a model. Remove it with:  .\install-autostart.ps1 -Remove
# -NormalPriority: run at Normal priority (Task Scheduler's default is below normal, which the models would inherit).
param([switch]$Remove, [switch]$NormalPriority, [string]$Name = 'Alter switcher')
$alter = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'alter-python.ps1')
if ($Remove) {
    Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed the task '$Name'."
    exit 0
}
$py = Get-AlterPython -Windowless
if (-not $py) { Write-Host 'No Python found (Strata''s bundled one or your own). See the setup guide.'; exit 1 }
$user = "$env:USERDOMAIN\$env:USERNAME"
$switcher = Join-Path $alter 'switcher\switcher.py'
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$switcher`"" -WorkingDirectory (Join-Path $alter 'switcher')
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$trigger.Delay = 'PT20S'   # let drives and the network come up first
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
if ($NormalPriority) { $settings.Priority = 4 }
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Starts the Alter model switcher at http://127.0.0.1:8090 (no model).' -Force | Out-Null
$t = Get-ScheduledTask -TaskName $Name
Write-Host "Registered '$Name': state $($t.State), runs at sign-in of $user with $py."
