# Creates a daily Windows task that deletes visitor records older than 90 days.
# Run from the project folder:   powershell -ExecutionPolicy Bypass -File deploy\windows\schedule_purge.ps1
# Change $Days only if the owner decides a different retention period.
# Remove later with:   Unregister-ScheduledTask -TaskName "NovaDoor visitor purge" -Confirm:$false
param([int]$Days = 90, [string]$At = "03:00")

$ErrorActionPreference = "Stop"
$Project = (Get-Location).Path
$Python  = Join-Path $Project ".venv\Scripts\python.exe"
$Script  = Join-Path $Project "scripts\purge_visitors.py"
if (-not (Test-Path $Python)) { throw "Run this from the project folder (.venv not found here)." }
if (-not (Test-Path $Script)) { throw "scripts\purge_visitors.py not found here." }
if ($Days -lt 1) { throw "Days must be at least 1." }

$Action   = New-ScheduledTaskAction -Execute $Python -Argument "`"$Script`" --days $Days --yes" -WorkingDirectory $Project
$Trigger  = New-ScheduledTaskTrigger -Daily -At $At
# StartWhenAvailable: if the laptop was off at 03:00, run as soon as it is on again.
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "NovaDoor visitor purge" -Action $Action -Trigger $Trigger -Settings $Settings `
  -Description "Deletes NovaDoor visitor records older than $Days days (DPDP Act)." -Force | Out-Null
Write-Host "Done. Visitors older than $Days days are deleted every day at $At."
Write-Host "The database (docker compose up -d) must be running at that time; if it is not, the task logs an error and tries again next day."
Write-Host "Test it now:  Start-ScheduledTask -TaskName 'NovaDoor visitor purge'"
