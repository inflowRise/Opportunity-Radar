"""Regression checks for the Windows local-production runner scripts.

The first production dry-run (2026-12-16) completed successfully in
main.py but run-local.ps1 still exited 1: in Windows PowerShell 5.1,
Start-Process -PassThru leaves ExitCode as $null unless the process
handle is cached before waiting, and $null -ne 0 reads as failure.
These checks pin the handle-caching pattern so it cannot regress.

They also pin the once-per-day live guard (2026-12-18): a missed-start
catch-up earlier in a day must not be followed by a second live append
at the normal trigger time, a failed run must not block a same-day
retry, and the scheduled task must catch up only once (never queue
one run per missed day).
"""

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_LOCAL = REPO_ROOT / "scripts" / "run-local.ps1"
REGISTER_TASK = REPO_ROOT / "scripts" / "register-local-task.ps1"
RUN_BACKUP = REPO_ROOT / "scripts" / "run-backup-local.ps1"
REGISTER_BACKUP_TASK = REPO_ROOT / "scripts" / "register-backup-task.ps1"


class LocalRunnerScriptTests(unittest.TestCase):
    def test_run_local_caches_process_handle_before_waiting(self):
        script = RUN_LOCAL.read_text(encoding="utf-8")
        handle_at = script.index("$ProcessHandle = $Process.Handle")
        wait_at = script.index("$Process.WaitForExit($RunTimeoutMinutes")
        self.assertLess(handle_at, wait_at)

    def test_run_local_reads_exit_code_into_named_variable(self):
        script = RUN_LOCAL.read_text(encoding="utf-8")
        self.assertIn("$ExitCode = $Process.ExitCode", script)
        self.assertIn("if ($null -eq $ExitCode)", script)
        self.assertNotIn("if ($Process.ExitCode -ne 0)", script)

    def test_once_per_day_guard_checks_marker_before_pulling(self):
        script = RUN_LOCAL.read_text(encoding="utf-8")
        self.assertIn(
            '$LastLiveRunFileName = "last-successful-live-run.txt"', script
        )
        # Live-only, with an explicit -Force bypass; dry-runs unblocked.
        self.assertIn("if ($Live -and -not $Force)", script)
        guard_at = script.index("if ($LastLiveRunDate -eq $RunDate)")
        pull_at = script.index("git fetch origin")
        self.assertLess(guard_at, pull_at)
        self.assertIn("Skipping live run", script)

    def test_once_per_day_marker_written_only_after_live_success(self):
        script = RUN_LOCAL.read_text(encoding="utf-8")
        failure_at = script.index("if ($ExitCode -ne 0)")
        marker_at = script.index(
            "Set-Content -Path $LastLiveRunPath -Value $RunDate"
        )
        # Marker write sits after the failure exit, inside the live
        # branch, so a failed or dry run never records a success date.
        self.assertLess(failure_at, marker_at)
        self.assertIn("if ($Live) {", script[marker_at - 400 : marker_at])

    def test_register_task_catches_up_once_and_never_queues(self):
        script = REGISTER_TASK.read_text(encoding="utf-8")
        self.assertIn("-StartWhenAvailable", script)
        self.assertIn("-WakeToRun", script)
        self.assertIn("-MultipleInstances IgnoreNew", script)
        self.assertNotIn("MultipleInstances Queue", script)
        self.assertNotIn("-RestartCount", script)

    def test_register_task_script_exists(self):
        self.assertTrue(REGISTER_TASK.is_file())


class LocalBackupScriptTests(unittest.TestCase):
    """Pins for the local Dropbox backup runner/task (2026-12-19).

    The backup runs on the owner's PC, not GitHub Actions: daily
    20:15 after the radar run, catch up once if missed, never queue
    per missed day, no restart on failure, and credential checks by
    key name only (values never printed).
    """

    def test_run_backup_caches_process_handle_before_waiting(self):
        script = RUN_BACKUP.read_text(encoding="utf-8")
        handle_at = script.index("$ProcessHandle = $Process.Handle")
        wait_at = script.index("$Process.WaitForExit($BackupTimeoutMinutes")
        self.assertLess(handle_at, wait_at)
        self.assertIn("$ExitCode = $Process.ExitCode", script)
        self.assertIn("if ($null -eq $ExitCode)", script)

    def test_run_backup_refuses_real_run_off_main(self):
        script = RUN_BACKUP.read_text(encoding="utf-8")
        self.assertIn("if (-not $DryRun -and $Branch -ne $ProductionBranch)",
                      script)
        self.assertIn("WARNING: dry-run backup from branch", script)
        self.assertIn('"--dry-run"', script)
        self.assertIn('"--force"', script)

    def test_register_backup_task_defaults_and_catch_up_once(self):
        script = REGISTER_BACKUP_TASK.read_text(encoding="utf-8")
        self.assertIn('[string]$TaskName = "OpportunityRadarBackup"', script)
        self.assertIn('[string]$DailyAt = "20:15"', script)
        self.assertIn("-StartWhenAvailable", script)
        self.assertIn("-WakeToRun", script)
        self.assertIn("-MultipleInstances IgnoreNew", script)
        self.assertNotIn("MultipleInstances Queue", script)
        self.assertNotIn("-RestartCount", script)
        self.assertIn("-LogonType Interactive", script)
        self.assertIn("-RunLevel Limited", script)

    def test_register_backup_task_checks_key_names_not_values(self):
        script = REGISTER_BACKUP_TASK.read_text(encoding="utf-8")
        for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET",
                    "DROPBOX_REFRESH_TOKEN"):
            self.assertIn(key, script)
        self.assertIn("values not shown", script)
        self.assertIn("Missing or empty key(s) in .env", script)
        # The verified-keys message lists names only.
        self.assertIn("$($RequiredEnvKeys -join ', ')", script)

    def test_backup_scripts_exist(self):
        self.assertTrue(RUN_BACKUP.is_file())
        self.assertTrue(REGISTER_BACKUP_TASK.is_file())
        self.assertTrue((REPO_ROOT / "scripts" / "backup_to_dropbox.py").is_file())
        self.assertTrue((REPO_ROOT / "scripts" / "dropbox_retention.py").is_file())


if __name__ == "__main__":
    unittest.main()
