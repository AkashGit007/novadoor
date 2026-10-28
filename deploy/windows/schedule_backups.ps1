# Creates two daily Windows tasks: database backup (02:30) and enrolled-faces backup (02:40).
# Run from the project folder:   powershell -ExecutionPolicy Bypass -File deploy\windows\schedule_backups.ps1
# Remove later:   Unregister-ScheduledTask -TaskName "NovaDoor database backup" -Confirm:$false   (same for "NovaDoor faces backup")
# The database backup needs Docker Desktop and the database running (docker compose ... up -d).
# The faces backup needs encrypted templates (scripts\encrypt_enrollment.py --yes): it REFUSES to copy unencrypted ones.
# Backups stay in data\backups on the SAME disk: copy that folder to another disk or computer regularly.
param([string]$DbAt = "02:30", [string]$FacesAt = "02:40")

$ErrorActionPreference = "Stop"
$Project = (Get-Location).Path
$Python  = Join-Path $Project ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run this from the project folder (.venv not found here)." }
foreach ($s in "backup_db.py", "backup_faces.py") {
  if (-not (Test-Path (Join-Path $Project "scripts\$s"))) { throw "scripts\$s not found here." }
}
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

function Add-Task($Name, $Script, $At, $Desc) {
  $Path = Join-Path $Project "scripts\$Script"
  $Action  = New-ScheduledTaskAction -Execute $Python -Argument "`"$Path`"" -WorkingDirectory $Project
  $Trigger = New-ScheduledTaskTrigger -Daily -At $At
  Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings -Description $Desc -Force | Out-Null
  Write-Host "Task '$Name' will run every day at $At."
}
Add-Task "NovaDoor database backup" "backup_db.py"    $DbAt    "Backs up the NovaDoor attendance database (keeps the newest 14)."
Add-Task "NovaDoor faces backup"    "backup_faces.py" $FacesAt "Backs up the encrypted enrolled faces (keeps the newest 14). Needs FACE_DATA_KEY kept separately."
Write-Host "Test now:  Start-ScheduledTask -TaskName 'NovaDoor database backup'  and  Start-ScheduledTask -TaskName 'NovaDoor faces backup'"
Write-Host "Then look in data\backups. REMEMBER: copy FACE_DATA_KEY (from .env) to a password manager: it is NOT in the backups."
