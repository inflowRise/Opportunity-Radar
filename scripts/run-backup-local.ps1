<#
.SYNOPSIS
  Run the local Dropbox repository backup (no GitHub Actions).

.DESCRIPTION
  Intended for the dedicated local production worktree checked out on
  `main`, scheduled daily by scripts\register-backup-task.ps1. The
  backup itself is scripts\backup_to_dropbox.py (standard library
  only): it fetches origin/main + origin/develop, bundles them with
  tags, skips the upload when that main is already on Dropbox,
  uploads to the Dropbox app folder, and applies retention.

  This wrapper:
    * refuses a real (non-dry) backup from a branch other than
      `main`; a dry-run may run from `develop` with a warning, so it
      can be tested from the development clone before merge;
    * takes an exclusive lock so two backups never overlap, writes a
      timestamped log under logs/ (pruned by age), and stops a hung
      backup after the named timeout;
    * uses .venv Python when present, else `py`, else `python`;
    * propagates the backup script's exit code.

  Dropbox credentials come only from the gitignored `.env` in this
  worktree (DROPBOX_APP_KEY / DROPBOX_APP_SECRET /
  DROPBOX_REFRESH_TOKEN). This script never prints their values.
  A dry-run needs no credentials and makes no Dropbox calls.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backup-local.ps1 -DryRun
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backup-local.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-backup-local.ps1 -Force
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

# Named policy values (one source of truth for this script).
$ProductionBranch = "main"
$BackupTimeoutMinutes = 15
$LogRetentionDays = 30
$LockFileName = "run-backup-local.lock"
$BackupScriptName = "backup_to_dropbox.py"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "logs"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$BackupScript = Join-Path $PSScriptRoot $BackupScriptName

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("run-backup-local-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

function Write-Log {
    param([string]$Message)
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line
}

# Exclusive lock: a second invocation fails fast instead of
# overlapping and racing the Dropbox upload/retention.
$LockPath = Join-Path $LogDir $LockFileName
try {
    $LockStream = [System.IO.File]::Open(
        $LockPath, [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
} catch {
    Write-Host "Another local backup is already in progress (lock: $LockPath). Exiting."
    exit 2
}

try {
    Set-Location $RepoRoot
    Write-Log "Opportunity-Radar local Dropbox backup starting (dryRun=$DryRun force=$Force) in $RepoRoot"

    $Branch = (git branch --show-current).Trim()
    if (-not $DryRun -and $Branch -ne $ProductionBranch) {
        throw "Real backups must use the production worktree on '$ProductionBranch'; current branch is '$Branch'. Use -DryRun to test from '$Branch'."
    }
    if ($Branch -ne $ProductionBranch) {
        Write-Log "WARNING: dry-run backup from branch '$Branch' (production uses '$ProductionBranch')."
    }

    if (Test-Path $VenvPython) {
        $PythonExe = $VenvPython
        $PythonArgs = @()
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        $PythonExe = "py"
        $PythonArgs = @("-3")
    } else {
        $PythonExe = "python"
        $PythonArgs = @()
    }

    $BackupArgs = @($BackupScript)
    if ($DryRun) { $BackupArgs += "--dry-run" }
    # Force is intentionally passed through only as an explicit operator
    # choice; normal scheduled runs should remain duplicate-safe.
    if ($Force) { $BackupArgs += "--force" }
    Write-Log "Running: $PythonExe $($PythonArgs -join ' ') $($BackupArgs -join ' ') (timeout $BackupTimeoutMinutes min)"

    $StdoutFile = Join-Path $LogDir "run-backup-local-stdout.tmp"
    $StderrFile = Join-Path $LogDir "run-backup-local-stderr.tmp"
    $Process = Start-Process -FilePath $PythonExe `
        -ArgumentList ($PythonArgs + $BackupArgs) `
        -WorkingDirectory $RepoRoot -NoNewWindow -PassThru `
        -RedirectStandardOutput $StdoutFile -RedirectStandardError $StderrFile

    # Windows PowerShell 5.1 quirk: with Start-Process -PassThru, the
    # process handle must be cached before waiting or ExitCode stays
    # $null after the process exits (and $null -ne 0 reads as failure).
    $ProcessHandle = $Process.Handle
    $Finished = $Process.WaitForExit($BackupTimeoutMinutes * 60 * 1000)
    if (-not $Finished) {
        $Process.Kill()
        throw "Backup exceeded $BackupTimeoutMinutes minutes and was stopped. Check Dropbox before re-running; a partial upload may already exist."
    }
    $Process.WaitForExit()
    $ExitCode = $Process.ExitCode

    foreach ($File in @($StdoutFile, $StderrFile)) {
        if (Test-Path $File) {
            Get-Content $File | ForEach-Object { Write-Log $_ }
            Remove-Item $File -Force
        }
    }

    # Prune old logs; never touch the current one.
    Get-ChildItem $LogDir -Filter "run-backup-local-*.log" |
        Where-Object { $_.FullName -ne $LogFile -and $_.LastWriteTime -lt (Get-Date).AddDays(-$LogRetentionDays) } |
        Remove-Item -Force

    if ($null -eq $ExitCode) {
        throw "backup_to_dropbox.py finished but its exit code could not be read. See $LogFile"
    }
    if ($ExitCode -ne 0) {
        throw "backup_to_dropbox.py exited with code $ExitCode. See $LogFile"
    }
    Write-Log "Local Dropbox backup finished successfully. Log: $LogFile"
    exit 0
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    exit 1
} finally {
    if ($LockStream) { $LockStream.Dispose() }
}
