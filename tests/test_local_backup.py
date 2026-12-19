"""Unit tests for scripts/backup_to_dropbox.py helpers (stdlib only).

No network and no real git mutation: only the pure helpers (filename,
milestone rules, .env parsing, duplicate-skip, bundle ref selection).
"""

import importlib.util
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location(
    "backup_to_dropbox", SCRIPTS / "backup_to_dropbox.py")
backup = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = backup
_spec.loader.exec_module(backup)
retention = backup.retention

NOW = datetime(2026, 12, 19, 14, 15, 0, tzinfo=timezone.utc)
SHA12 = "51870eabc811"


class FilenameTests(unittest.TestCase):
    def test_filename_format(self):
        self.assertEqual(
            backup.build_bundle_filename(NOW, SHA12, milestone=False),
            "Facebook-Ad-Niche-20261219T141500Z-51870eabc811-"
            "local20261219141500.bundle")
        self.assertEqual(
            backup.build_bundle_filename(NOW, SHA12, milestone=True),
            "Facebook-Ad-Niche-20261219T141500Z-51870eabc811-"
            "local20261219141500-milestone.bundle")

    def test_filename_round_trips_through_retention_regex(self):
        for milestone in (False, True):
            name = backup.build_bundle_filename(NOW, SHA12, milestone)
            entry = retention.parse_entry(
                {".tag": "file", "name": name, "size": 1, "rev": "r"})
            self.assertIsNotNone(entry, name)
            self.assertEqual(entry.sha12, SHA12)
            self.assertEqual(entry.milestone, milestone)


class MilestoneTests(unittest.TestCase):
    def test_tag_rules(self):
        self.assertTrue(backup.milestone_from_tags(["v1.2.0"]))
        self.assertTrue(backup.milestone_from_tags(["milestone-2026-12"]))
        self.assertFalse(backup.milestone_from_tags(["backup-2026", ""]))
        self.assertFalse(backup.milestone_from_tags([]))

    def test_subject_rules(self):
        for subject in ("feat: add source", "feat(sources): add source",
                        "feature: x", "release!: x", "milestone: x",
                        "Feat: capitalised"):
            self.assertTrue(backup.milestone_from_subjects([subject]),
                            subject)
        for subject in ("fix: bug", "docs: wrap lines",
                        "Merge pull request #37", "feat without colon"):
            self.assertFalse(backup.milestone_from_subjects([subject]),
                             subject)

    def test_line_threshold(self):
        numstat = "120\t30\tsrc/a.py\n40\t10\tmain.py\n-\t-\tconfig/b.bin\n"
        self.assertEqual(backup.changed_lines_from_numstat(numstat), 200)
        self.assertEqual(backup.changed_lines_from_numstat(""), 0)
        self.assertTrue(backup.milestone_reason([], [], 200))
        self.assertEqual(backup.milestone_reason([], [], 199), "")

    def test_reason_priority(self):
        self.assertIn("tag", backup.milestone_reason(["v2"], ["feat: x"], 999))
        self.assertIn("subject",
                      backup.milestone_reason([], ["feat: x"], 999))


class EnvParsingTests(unittest.TestCase):
    def test_quotes_comments_and_empty(self):
        values = backup.parse_env_text(
            "# comment\n"
            "\n"
            "DROPBOX_APP_KEY=plain\n"
            'DROPBOX_APP_SECRET="double quoted"\n'
            "DROPBOX_REFRESH_TOKEN='single quoted'\n"
            "EMPTY=\n"
            "export EXPORTED=value\n"
            "not a setting\n"
            "SPACED = spaced value \n")
        self.assertEqual(values["DROPBOX_APP_KEY"], "plain")
        self.assertEqual(values["DROPBOX_APP_SECRET"], "double quoted")
        self.assertEqual(values["DROPBOX_REFRESH_TOKEN"], "single quoted")
        self.assertEqual(values["EMPTY"], "")
        self.assertEqual(values["EXPORTED"], "value")
        self.assertEqual(values["SPACED"], "spaced value")
        self.assertNotIn("not a setting", values)

    def test_environment_wins_over_env_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            env_file = Path(temp_dir) / ".env"
            env_file.write_text(
                "DROPBOX_APP_KEY=from-file\n"
                "DROPBOX_APP_SECRET=file-secret\n", encoding="utf-8")
            credentials = backup.load_credentials(
                env={"DROPBOX_APP_KEY": "from-env"}, env_file=env_file)
        self.assertEqual(credentials["DROPBOX_APP_KEY"], "from-env")
        self.assertEqual(credentials["DROPBOX_APP_SECRET"], "file-secret")
        self.assertEqual(credentials["DROPBOX_REFRESH_TOKEN"], "")


class DecisionHelperTests(unittest.TestCase):
    def test_duplicate_skip_decision(self):
        existing = object()
        self.assertTrue(backup.should_skip_upload(existing, force=False))
        self.assertFalse(backup.should_skip_upload(existing, force=True))
        self.assertFalse(backup.should_skip_upload(None, force=False))

    def test_bundle_ref_selection(self):
        self.assertEqual(
            backup.select_bundle_refs({backup.MAIN_REF, backup.DEVELOP_REF}),
            [backup.MAIN_REF, backup.DEVELOP_REF, "--tags"])
        self.assertEqual(
            backup.select_bundle_refs({backup.MAIN_REF}),
            [backup.MAIN_REF, "--tags"])
        with self.assertRaises(backup.BackupError):
            backup.select_bundle_refs({backup.DEVELOP_REF})


if __name__ == "__main__":
    unittest.main()
