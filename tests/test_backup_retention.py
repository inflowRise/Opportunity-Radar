"""Unit tests for scripts/dropbox_retention.py (stdlib only)."""

import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent
          / "scripts" / "dropbox_retention.py")
_spec = importlib.util.spec_from_file_location("dropbox_retention", SCRIPT)
retention = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = retention
_spec.loader.exec_module(retention)

NOW = datetime(2027, 6, 15, 2, 17, tzinfo=timezone.utc)


def make_entry(days_ago, sha="aaaaaaaaaaaa", milestone=False, size=100_000,
               run=1):
    ts = NOW - timedelta(days=days_ago)
    suffix = "-milestone" if milestone else ""
    name = (f"Facebook-Ad-Niche-{ts:%Y%m%dT%H%M%SZ}-{sha}"
            f"-run{run}{suffix}.bundle")
    return retention.Entry(
        name=name, path="/" + name, size=size, rev="rev" + name,
        timestamp=ts, sha12=sha, milestone=milestone)


class ParseEntryTests(unittest.TestCase):
    def test_parses_bundle_and_milestone(self):
        raw = {".tag": "file", "size": 123, "rev": "r1",
               "name": "Facebook-Ad-Niche-20261215T152011Z-ebe26948e0fd-"
                       "run49574424091.bundle",
               "path_lower": "/facebook-ad-niche-20261215t152011z-"
                             "ebe26948e0fd-run49574424091.bundle"}
        entry = retention.parse_entry(raw)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.sha12, "ebe26948e0fd")
        self.assertFalse(entry.milestone)

        raw["name"] = ("Facebook-Ad-Niche-20261215T160824Z-bc9371d0d339-"
                       "run49585191194-milestone.bundle")
        self.assertTrue(retention.parse_entry(raw).milestone)

    def test_parses_local_bundle_and_milestone(self):
        # Local backups end in -local<digits>; old GitHub-era bundles
        # end in -run<digits>. Both must parse for retention.
        raw = {".tag": "file", "size": 123, "rev": "r2",
               "name": "Facebook-Ad-Niche-20261219T141500Z-51870eabc811-"
                       "local20261219141500.bundle",
               "path_lower": "/facebook-ad-niche-20261219t141500z-"
                             "51870eabc811-local20261219141500.bundle"}
        entry = retention.parse_entry(raw)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.sha12, "51870eabc811")
        self.assertFalse(entry.milestone)

        raw["name"] = ("Facebook-Ad-Niche-20261219T141500Z-51870eabc811-"
                       "local20261219141500-milestone.bundle")
        self.assertTrue(retention.parse_entry(raw).milestone)

    def test_ignores_non_bundles(self):
        for raw in (
            {".tag": "folder", "name": "subdir"},
            {".tag": "file", "name": "notes.txt"},
            {".tag": "file", "name": "Other-20261215T152011Z-ebe26948e0fd-"
                                     "run1.bundle"},
            {".tag": "file", "name": "Facebook-Ad-Niche-backup.bundle"},
        ):
            self.assertIsNone(retention.parse_entry(raw), raw)


class CheckShaTests(unittest.TestCase):
    def test_finds_newest_bundle_for_commit(self):
        older = make_entry(3, sha="abc123abc123", run=1)
        newer = make_entry(1, sha="abc123abc123", run=2)
        other = make_entry(0, sha="def456def456", run=3)
        found = retention.newest_bundle_for_sha(
            [older, other, newer], "ABC123ABC123")
        self.assertEqual(found.name, newer.name)

    def test_missing_commit_returns_none(self):
        entries = [make_entry(0, sha="abc123abc123", run=1)]
        self.assertIsNone(
            retention.newest_bundle_for_sha(entries, "000000000000"))
        self.assertIsNone(retention.newest_bundle_for_sha([], "abc123abc123"))


class SelectRetentionTests(unittest.TestCase):
    def test_running_window_and_caps(self):
        # 90 daily backups: keep latest 14 running plus weekly/monthly
        # representatives, never more than the hard count cap.
        entries = [make_entry(d, sha=f"{d:012x}", run=d) for d in range(90)]
        keep, delete = retention.select_retention(entries, now=NOW)
        kept_names = {e.name for e in keep}
        for d in range(retention.KEEP_RUNNING):
            self.assertIn(entries[d].name, kept_names)
        self.assertLessEqual(len(keep), retention.MAX_BACKUPS)
        self.assertEqual(len(keep) + len(delete), 90)
        # The oldest daily backups fall out of every window.
        self.assertIn(entries[89].name, {e.name for e in delete})

    def test_pinned_and_newest_never_deleted(self):
        pinned = make_entry(400, sha="ebe26948e0fd", run=99)
        entries = [make_entry(d, sha=f"{d:012x}", run=d) for d in range(30)]
        entries.append(pinned)
        keep, delete = retention.select_retention(entries, now=NOW)
        self.assertIn(pinned.name, {e.name for e in keep})
        self.assertIn(entries[0].name, {e.name for e in keep})
        self.assertNotIn(pinned.name, {e.name for e in delete})

    def test_milestones_deduped_by_commit_and_capped(self):
        entries = []
        # 15 milestone commits, each backed up twice (push + manual).
        for i in range(15):
            sha = f"{1000 + i:012x}"
            entries.append(make_entry(30 + i * 10, sha=sha,
                                      milestone=True, run=i))
            entries.append(make_entry(31 + i * 10, sha=sha,
                                      milestone=True, run=100 + i))
        keep, _ = retention.select_retention(entries, now=NOW)
        milestone_kept = [e for e in keep if "milestone" in e.reasons]
        self.assertEqual(len(milestone_kept), retention.KEEP_MILESTONES)
        self.assertEqual(len({e.sha12 for e in milestone_kept}),
                         retention.KEEP_MILESTONES)

    def test_monthly_keeps_one_per_month(self):
        # One backup a month for 18 months, plus today's.
        entries = [make_entry(0, sha="000000000000", run=0)]
        for m in range(1, 19):
            entries.append(make_entry(m * 30, sha=f"{m:012x}", run=m))
        keep, delete = retention.select_retention(entries, now=NOW)
        # Months inside the 12-month window survive; older ones do not
        # (unless pinned/milestone, which these are not).
        kept_shas = {e.sha12 for e in keep}
        self.assertIn(f"{6:012x}", kept_shas)
        self.assertNotIn(f"{18:012x}", kept_shas)

    def test_size_cap_trims_lowest_priority(self):
        big = 100 * 1024 * 1024  # 100 MiB each; cap is 512 MiB
        entries = [make_entry(d, sha=f"{d:012x}", run=d, size=big)
                   for d in range(20)]
        keep, delete = retention.select_retention(entries, now=NOW)
        self.assertLessEqual(sum(e.size for e in keep),
                             retention.MAX_TOTAL_BYTES)
        self.assertIn(entries[0].name, {e.name for e in keep})
        self.assertTrue(delete)

    def test_just_uploaded_protected(self):
        entries = [make_entry(d, sha=f"{d:012x}", run=d) for d in range(60)]
        odd = entries[50]
        keep, _ = retention.select_retention(
            entries, now=NOW, just_uploaded=odd.name)
        self.assertIn(odd.name, {e.name for e in keep})

    def test_empty(self):
        self.assertEqual(retention.select_retention([], now=NOW), ([], []))


if __name__ == "__main__":
    unittest.main()
