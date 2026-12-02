# Register the daily ingest with Windows Task Scheduler.
# Run once:  powershell -ExecutionPolicy Bypass -File scripts\register_daily.ps1
# Remove:    Unregister-ScheduledTask -TaskName "SM Daily Ingest" -Confirm:$false

param([string]$At = "19:10")

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$powershell = (Get-Command powershell -ErrorAction Stop).Source

$action = New-ScheduledTaskAction `
    -Execute $powershell `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\daily.ps1`"" `
    -WorkingDirectory $root

$trigger = New-ScheduledTaskTrigger `
    -Weekly `
    -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
    -At $At

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask `
    -TaskName "SM Daily Ingest" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "AMFI NAV + NSE bhavcopy into the local warehouse" `
    -Force | Out-Null

Write-Host "Registered 'SM Daily Ingest' weekdays at $At"
Write-Host "Working directory: $root"
Write-Host "Test now:          uv run sm daily"
Write-Host "Remove:            Unregister-ScheduledTask -TaskName 'SM Daily Ingest' -Confirm:`$false"
