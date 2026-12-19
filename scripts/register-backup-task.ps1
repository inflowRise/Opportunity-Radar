<#
.SYNOPSIS
  Register the daily local Dropbox backup in Windows Task Scheduler.

.DESCRIPTION
  Run this once, from the production worktree (checked out on
  `main`), in a normal (non-admin) PowerShell window:

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-backup-task.ps1

  The task runs scripts\run-backup-local.ps1 every day at the named
  local time (default 20:15, after the 20:00 radar run while the PC
  is awake). The backup process runs entirely on this computer;
  GitHub Actions is not involved. Settings chosen for a home PC:
    * StartWhenAvailable - if the PC was off at the scheduled time,
      run once as soon as it is back (catch-up once, never one
      queued run per missed day; the backup also skips uploading
      when main is unchanged, so a catch-up is cheap);
    * WakeToRun - wake the PC from sleep for the backup (a fully
      shut down PC cannot be woken this way);
    * allow starting/staying on battery power;
    * ignore a new instance if one is already running;
    * no automatic restart on failure - a failed backup must be
      checked before re-running.

  The task runs as the current user, only while that user is
  logged on, so it can read the gitignored `.env` in this worktree.
  No password is stored.

  Preconditions checked here (key names only, values never printed):
  branch is `main`, `.env` exists and contains non-empty
  DROPBOX_APP_KEY, DROPBOX_APP_SECRET and DROPBOX_REFRESH_TOKEN.

  To inspect or remove it later:
    Get-ScheduledTaskInfo -TaskName OpportunityRadarBackup
    Unregister-ScheduledTask -TaskName OpportunityRadarBackup
#>
[CmdletBinding()]
param(
    [string]$TaskName = "OpportunityRadarBackup",
    [string]$DailyAt = "20:15"
)

$ErrorActionPreference = "Stop"

# Named policy values (one source of truth for this script).
$ExecutionTimeLimitMinutes = 20
$ProductionBranch = "main"
$RequiredEnvKeys = @(
    "DROPBOX_APP_KEY",
    "DROPBOX_APP_SECRET",
    "DROPBOX_REFRESH_TOKEN"
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$RunnerScript = Join-Path $PSScriptRoot "run-backup-local.ps1"
$EnvFile = Join-Path $RepoRoot ".env"

Set-Location $RepoRoot
$Branch = (git branch --show-current).Trim()
if ($Branch -ne $ProductionBranch) {
    throw "Register the backup task from the production worktree on '$ProductionBranch'; current branch is '$Branch'."
}
if (-not (Test-Path $EnvFile)) {
    throw "No .env in $RepoRoot. Add the DROPBOX_* keys there first (never commit it)."
}

# Check required key names are present and non-empty. Values are
# never printed, logged, or returned.
$PresentKeys = @{}
foreach ($Line in Get-Content $EnvFile) {
    $Trimmed = $Line.Trim()
    if (-not $Trimmed -or $Trimmed.StartsWith("#")) { continue }
    $Parts = $Trimmed -split "=", 2
    if ($Parts.Count -lt 2) { continue }
    $KeyName = $Parts[0].Trim()
    $KeyValue = $Parts[1].Trim().Trim('"').Trim("'")
    if ($KeyValue) { $PresentKeys[$KeyName] = $true }
}
$MissingKeys = @($RequiredEnvKeys | Where-Object { -not $PresentKeys.ContainsKey($_) })
if ($MissingKeys.Count -gt 0) {
    throw "Missing or empty key(s) in .env: $($MissingKeys -join ', '). Add them to $EnvFile (values are never printed here)."
}
Write-Host "Verified .env contains: $($RequiredEnvKeys -join ', ') (values not shown)."

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$RunnerScript`"" `
    -WorkingDirectory $RepoRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $DailyAt

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -WakeToRun `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes $ExecutionTimeLimitMinutes)

$Principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Opportunity-Radar daily local Dropbox repository backup (main worktree; runs on this PC, not GitHub Actions)." `
    -Force | Out-Null

Write-Host "Registered '$TaskName': daily at $DailyAt local time, from $RepoRoot"
Get-ScheduledTaskInfo -TaskName $TaskName |
    Select-Object TaskName, LastRunTime, LastTaskResult, NextRunTime |
    Format-List
