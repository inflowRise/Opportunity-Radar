<#
.SYNOPSIS
  Run Opportunity-Radar locally for production (or a dry-run check).

.DESCRIPTION
  Intended for a dedicated local production worktree checked out on
  `main`, separate from the development clone on `develop`. The script:
    * refuses to run from a dirty tree or (for live runs) a branch
      other than `main`;
    * fast-forward pulls `origin/main` so production always runs
      merged, tested code;
    * creates `.venv` if needed and reinstalls dependencies only
      when requirements.txt changes;
    * forces SIGNAL_CACHE_BACKEND=sheets so signal state lives in
      the machine-owned SignalState tab of the configured Google
      Sheet, not in a disposable local cache file;
    * takes an exclusive lock so two runs can never overlap, writes
      a timestamped log under logs/, and stops a hung run after
      the named timeout;
    * runs live at most once per calendar day: a successful live
      run records its date in logs/, and a later live invocation
      the same day (for example a missed-start catch-up followed
      by the normal evening trigger) skips cleanly instead of
      appending twice. A failed live run records nothing, so a
      retry the same day is still allowed. Dry-runs are never
      blocked. Pass -Force with -Live only for a deliberate
      same-day re-run.

  Secrets come only from the gitignored `.env` / `credentials.json`
  in this worktree. This script never prints their values.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-local.ps1 -DryRun
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-local.ps1 -Live
#>
[CmdletBinding()]
param(
    [switch]$Live,
    [switch]$DryRun,
    [switch]$SkipPull,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

# Named policy values (one source of truth for this script).
$ProductionBranch = "main"
$RunTimeoutMinutes = 30
$LogRetentionDays = 30
$SignalCacheBackend = "sheets"
$LockFileName = "run-local.lock"
$RequirementsHashFileName = "requirements.sha256"
$LastLiveRunFileName = "last-successful-live-run.txt"
$RunDateFormat = "yyyy-MM-dd"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "logs"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$RequirementsFile = Join-Path $RepoRoot "requirements.txt"
$LastLiveRunPath = Join-Path $LogDir $LastLiveRunFileName
# The guard keys on the date the run starts, so a run that starts
# before midnight and finishes after it does not block the next day.
$RunDate = Get-Date -Format $RunDateFormat

if ($Live -and $DryRun) {
    throw "Pass only one of -Live or -DryRun."
}
if (-not $Live -and -not $DryRun) {
    throw "Pass -Live for a production run or -DryRun for a check."
}
if ($Force -and -not $Live) {
    throw "-Force only applies to -Live (it bypasses the once-per-day guard)."
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("run-local-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

function Write-Log {
    param([string]$Message)
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Host $line
    Add-Content -Path $LogFile -Value $line
}

# Exclusive lock: a second invocation fails fast instead of
# overlapping and appending twice.
$LockPath = Join-Path $LogDir $LockFileName
try {
    $LockStream = [System.IO.File]::Open(
        $LockPath, [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
} catch {
    Write-Host "Another local run is already in progress (lock: $LockPath). Exiting."
    exit 2
}

try {
    Set-Location $RepoRoot
    Write-Log "Opportunity-Radar local run starting (live=$Live dryRun=$DryRun force=$Force) in $RepoRoot"

    $Branch = (git branch --show-current).Trim()
    if ($Live -and $Branch -ne $ProductionBranch) {
        throw "Live runs must use the production worktree on '$ProductionBranch'; current branch is '$Branch'."
    }
    if ($Branch -ne $ProductionBranch) {
        Write-Log "WARNING: dry-run from branch '$Branch' (production uses '$ProductionBranch')."
    }

    $Dirty = git status --porcelain
    if ($Dirty) {
        throw "Working tree is not clean; refusing to run production code with local edits:`n$Dirty"
    }

    # Once-per-day guard: a missed-start catch-up earlier today must
    # not be followed by a second live append at the normal trigger
    # time. Only a successful live run writes the marker (below), so
    # a failed run never blocks a same-day retry.
    if ($Live -and -not $Force) {
        $LastLiveRunRaw = if (Test-Path $LastLiveRunPath) {
            Get-Content $LastLiveRunPath -Raw
        } else { "" }
        $LastLiveRunDate = if ($LastLiveRunRaw) { $LastLiveRunRaw.Trim() } else { "" }
        if ($LastLiveRunDate -eq $RunDate) {
            Write-Log "Skipping live run: a live run already succeeded today ($RunDate). Pass -Force only for a deliberate same-day re-run."
            exit 0
        }
    }
    if ($Live -and $Force) {
        Write-Log "WARNING: -Force given; bypassing the once-per-day guard for $RunDate."
    }

    if (-not $SkipPull) {
        Write-Log "Fetching and fast-forward pulling origin/$ProductionBranch ..."
        git fetch origin $ProductionBranch
        if ($LASTEXITCODE -ne 0) { throw "git fetch failed." }
        git pull --ff-only origin $ProductionBranch
        if ($LASTEXITCODE -ne 0) { throw "git pull --ff-only failed; tree may have diverged. Stop and report." }
    }
    Write-Log ("Commit: " + (git rev-parse --short HEAD).Trim())

    if (-not (Test-Path $VenvPython)) {
        Write-Log "Creating .venv ..."
        if (Get-Command py -ErrorAction SilentlyContinue) {
            py -3.11 -m venv .venv
            if ($LASTEXITCODE -ne 0) { py -3 -m venv .venv }
        } else {
            python -m venv .venv
        }
        if (-not (Test-Path $VenvPython)) { throw "Failed to create .venv." }
    }

    $HashFile = Join-Path $LogDir $RequirementsHashFileName
    $CurrentHash = (Get-FileHash $RequirementsFile -Algorithm SHA256).Hash
    $StoredHash = if (Test-Path $HashFile) { (Get-Content $HashFile -Raw).Trim() } else { "" }
    if ($CurrentHash -ne $StoredHash) {
        Write-Log "Installing dependencies from requirements.txt ..."
        & $VenvPython -m pip install --quiet --upgrade pip
        & $VenvPython -m pip install --quiet -r $RequirementsFile
        if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
        Set-Content -Path $HashFile -Value $CurrentHash
    }

    # Production state lives in the Google Sheet (SignalState tab),
    # so the local cache file stays disposable. Process environment
    # wins over .env in config/settings.py (load_dotenv, no override).
    # Production state belongs in the machine-owned Sheet, not in this
    # worktree's disposable cache, so override any inherited local setting.
    $env:SIGNAL_CACHE_BACKEND = $SignalCacheBackend
    Write-Log "SIGNAL_CACHE_BACKEND=$SignalCacheBackend"

    $ModeArg = if ($Live) { "--live" } else { "--dry-run" }
    Write-Log "Running: python main.py $ModeArg (timeout $RunTimeoutMinutes min)"

    $StdoutFile = Join-Path $LogDir "run-local-stdout.tmp"
    $StderrFile = Join-Path $LogDir "run-local-stderr.tmp"
    $Process = Start-Process -FilePath $VenvPython `
        -ArgumentList @("main.py", $ModeArg) `
        -WorkingDirectory $RepoRoot -NoNewWindow -PassThru `
        -RedirectStandardOutput $StdoutFile -RedirectStandardError $StderrFile

    # Windows PowerShell 5.1 quirk: with Start-Process -PassThru, the
    # process handle must be cached before waiting or ExitCode stays
    # $null after the process exits (and $null -ne 0 reads as failure).
    $ProcessHandle = $Process.Handle
    $Finished = $Process.WaitForExit($RunTimeoutMinutes * 60 * 1000)
    if (-not $Finished) {
        $Process.Kill()
        throw "Run exceeded $RunTimeoutMinutes minutes and was stopped. Check whether it appended before timing out before re-running."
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
    Get-ChildItem $LogDir -Filter "run-local-*.log" |
        Where-Object { $_.FullName -ne $LogFile -and $_.LastWriteTime -lt (Get-Date).AddDays(-$LogRetentionDays) } |
        Remove-Item -Force

    if ($null -eq $ExitCode) {
        throw "main.py finished but its exit code could not be read. See $LogFile"
    }
    if ($ExitCode -ne 0) {
        throw "main.py exited with code $ExitCode. See $LogFile"
    }
    if ($Live) {
        # Record success for the once-per-day guard. The append has
        # already happened, so a marker failure must not fail the
        # run (that could invite a duplicate re-run); warn loudly.
        try {
            Set-Content -Path $LastLiveRunPath -Value $RunDate
        } catch {
            Write-Log "WARNING: live run succeeded but the once-per-day marker could not be written ($LastLiveRunPath): $($_.Exception.Message)"
        }
    }
    Write-Log "Local run finished successfully. Log: $LogFile"
    exit 0
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    exit 1
} finally {
    if ($LockStream) { $LockStream.Dispose() }
}
