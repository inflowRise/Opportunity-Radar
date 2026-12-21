#!/usr/bin/env python3
"""Dropbox backup retention for the Facebook-Ad-Niche repository bundles.

Also answers the pre-upload duplicate check (--check-sha12): whether a
bundle for a given commit already exists, so the local daily backup
can skip re-uploading an unchanged main. Otherwise it runs after a
successful bundle upload (see scripts/backup_to_dropbox.py, run
locally on the owner's computer, not GitHub Actions)
and deletes old bundles from the Dropbox app folder so the free-tier
2 GB account does not fill up. Standard library only.

Bundle names from the earlier GitHub-hosted era end in
``-run<digits>``; local backups end in ``-local<digits>``. Both are
accepted so old bundles stay under retention.

Retention policy (owner-approved 2026-12-15):
  * Running / sequential: the latest 14 backups, whatever triggered them.
  * Main / milestone versions: the latest 12 milestone backups
    (newest bundle per milestone commit; see backup.yml for how a
    backup earns the "-milestone" filename suffix), plus any pinned
    commit below, which is never auto-deleted.
  * Long-term: the newest backup of each of the last 8 ISO weeks and
    the newest backup of each of the last 12 months.
  * Hard caps: at most 40 bundles and at most 512 MiB in total for
    this repository (25% of the 2 GB free tier, leaving room for
    other uses). When a cap binds, the lowest-priority, oldest
    backups are deleted first.

Safety rules:
  * Only files in the app-folder root whose names match the exact
    bundle pattern are ever considered; anything else is ignored.
  * The newest backup, the just-uploaded backup, and pinned backups
    are never deleted.
  * Deletion uses Dropbox delete_v2 with parent_rev, so a file that
    changed since listing is not deleted.
  * Errors are reported with Dropbox's error_summary only; response
    bodies and credentials are never printed.

Required Dropbox app scopes (App folder access):
  files.content.write  (upload + delete; already granted)
  files.metadata.read  (list_folder; must be added for retention)
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

# --- Policy -----------------------------------------------------------------

KEEP_RUNNING = 14          # latest sequential backups
KEEP_MILESTONES = 12       # latest milestone ("main version") backups
KEEP_WEEKLY_WEEKS = 8      # newest backup per ISO week, last 8 weeks
KEEP_MONTHLY_MONTHS = 12   # newest backup per month, last 12 months
MAX_BACKUPS = 40           # hard count cap
BYTES_PER_KIBIBYTE = 1024
MAX_TOTAL_MEBIBYTES = 512
MAX_TOTAL_BYTES = (
    MAX_TOTAL_MEBIBYTES * BYTES_PER_KIBIBYTE * BYTES_PER_KIBIBYTE
)  # hard size cap: 512 MiB
APPROXIMATE_DAYS_PER_MONTH = 31
UNRANKED_TIER = 99
DROPBOX_REQUEST_TIMEOUT_SECONDS = 60
DROPBOX_LIST_FOLDER_LIMIT = 2000
# --check-sha12 exit codes: 0 = a bundle for that commit already
# exists (skip the upload); 10 = none exists (back up now). Any other
# non-zero exit is an error; the local backup then backs up anyway
# rather than risk a missing backup over a failed check.
CHECK_EXIT_ALREADY_BACKED_UP = 0
CHECK_EXIT_NOT_BACKED_UP = 10
BUNDLE_FILENAME_PREFIX = "Facebook-Ad-Niche"

# Commits whose bundles are pinned forever (never auto-deleted).
# ebe26948e0fd: first verified Dropbox backup; restore drill completed
# from this exact bundle on 2026-12-15.
PINNED_SHA12 = {"ebe26948e0fd"}

BUNDLE_RE = re.compile(
    r"^" + re.escape(BUNDLE_FILENAME_PREFIX) + r"-"
    r"(?P<ts>\d{8}T\d{6}Z)-"
    r"(?P<sha>[0-9a-f]{12})-"
    r"(?:run|local)(?P<run>\d+)"
    r"(?P<milestone>-milestone)?"
    r"(?: \(\d+\))?"  # Dropbox autorename suffix, if it ever happens
    r"\.bundle$"
)

# Keep-priority tiers; lower wins when a hard cap binds.
TIER_NEWEST = 0
TIER_PINNED = 1
TIER_MILESTONE = 2
TIER_RUNNING = 3
TIER_MONTHLY = 4
TIER_WEEKLY = 5


@dataclass
class Entry:
    name: str
    path: str
    size: int
    rev: str
    timestamp: datetime
    sha12: str
    milestone: bool
    reasons: list = field(default_factory=list)
    tier: int = UNRANKED_TIER


def parse_entry(raw):
    """Return an Entry for a Dropbox list_folder item, or None to ignore it."""
    if not isinstance(raw, dict) or raw.get(".tag") != "file":
        return None
    name = raw.get("name") or ""
    match = BUNDLE_RE.match(name)
    if not match:
        return None
    try:
        timestamp = datetime.strptime(match.group("ts"), "%Y%m%dT%H%M%SZ")
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return Entry(
        name=name,
        path=raw.get("path_lower") or ("/" + name),
        size=int(raw.get("size") or 0),
        rev=raw.get("rev") or "",
        timestamp=timestamp,
        sha12=match.group("sha"),
        milestone=bool(match.group("milestone")),
    )


def _mark(entry, tier, reason):
    entry.reasons.append(reason)
    entry.tier = min(entry.tier, tier)


def newest_bundle_for_sha(entries, sha12):
    """Return the newest bundle entry for a commit, or None."""
    wanted = (sha12 or "").strip().lower()
    matches = [e for e in entries if e.sha12.lower() == wanted]
    if not matches:
        return None
    return max(matches, key=lambda e: (e.timestamp, e.name))


def select_retention(entries, now=None, just_uploaded=None):
    """Split parsed entries into (keep, delete) per the policy above.

    `entries` is a list of Entry; `now` defaults to the newest entry's
    timestamp so the weekly/monthly windows anchor on the backups
    themselves. Returns (keep, delete), each newest-first.

    Selection is priority-based rather than simply age-based: recent runs,
    milestones, pinned history, and calendar-period representatives all get
    a chance to survive before the hard count and size caps are applied.
    """
    if not entries:
        return [], []
    ordered = sorted(entries, key=lambda e: (e.timestamp, e.name), reverse=True)
    if now is None:
        now = ordered[0].timestamp

    for entry in ordered:
        entry.reasons = []
        entry.tier = UNRANKED_TIER

    # Newest overall and the just-uploaded bundle: never deleted.
    _mark(ordered[0], TIER_NEWEST, "newest")
    if just_uploaded:
        for entry in ordered:
            if entry.name == just_uploaded:
                _mark(entry, TIER_NEWEST, "just-uploaded")

    # Pinned milestone commits: never deleted.
    for entry in ordered:
        if entry.sha12 in PINNED_SHA12:
            _mark(entry, TIER_PINNED, "pinned")

    # Milestone ("main version") backups: newest bundle per milestone
    # commit, latest KEEP_MILESTONES commits.
    seen_milestone_sha = set()
    milestone_kept = 0
    for entry in ordered:
        if not entry.milestone or entry.sha12 in seen_milestone_sha:
            continue
        seen_milestone_sha.add(entry.sha12)
        if milestone_kept < KEEP_MILESTONES:
            _mark(entry, TIER_MILESTONE, "milestone")
            milestone_kept += 1

    # Running / sequential: latest KEEP_RUNNING backups.
    for entry in ordered[:KEEP_RUNNING]:
        _mark(entry, TIER_RUNNING, "running")

    # Monthly: newest backup per calendar month, last 12 months.
    monthly_cutoff = now - timedelta(days=KEEP_MONTHLY_MONTHS * APPROXIMATE_DAYS_PER_MONTH)
    seen_months = set()
    for entry in ordered:
        if entry.timestamp < monthly_cutoff:
            continue
        key = (entry.timestamp.year, entry.timestamp.month)
        if key not in seen_months:
            seen_months.add(key)
            _mark(entry, TIER_MONTHLY, "monthly")

    # Weekly: newest backup per ISO week, last 8 weeks.
    weekly_cutoff = now - timedelta(weeks=KEEP_WEEKLY_WEEKS)
    seen_weeks = set()
    for entry in ordered:
        if entry.timestamp < weekly_cutoff:
            continue
        iso = entry.timestamp.isocalendar()
        key = (iso[0], iso[1])
        if key not in seen_weeks:
            seen_weeks.add(key)
            _mark(entry, TIER_WEEKLY, "weekly")

    candidates = [e for e in ordered if e.reasons]
    expired = [e for e in ordered if not e.reasons]

    # Enforce hard caps by priority: tier first, then newest first.
    # Newest/just-uploaded and pinned always survive, even over a cap.
    candidates.sort(key=lambda e: (e.tier, -e.timestamp.timestamp(), e.name))
    keep, capped = [], []
    kept_bytes = 0
    for entry in candidates:
        if entry.tier <= TIER_PINNED:
            keep.append(entry)
            kept_bytes += entry.size
        elif len(keep) < MAX_BACKUPS and kept_bytes + entry.size <= MAX_TOTAL_BYTES:
            keep.append(entry)
            kept_bytes += entry.size
        else:
            capped.append(entry)

    keep.sort(key=lambda e: (e.timestamp, e.name), reverse=True)
    delete = sorted(
        expired + capped, key=lambda e: (e.timestamp, e.name), reverse=True
    )
    return keep, delete


# --- Dropbox API ------------------------------------------------------------

DROPBOX_API_HOST = "https://api.dropboxapi.com"
API_BASE = f"{DROPBOX_API_HOST}/2"
OAUTH_TOKEN_URL = f"{DROPBOX_API_HOST}/oauth2/token"


class DropboxError(Exception):
    def __init__(self, status, summary, missing_scope=False):
        super().__init__(summary)
        self.status = status
        self.summary = summary
        self.missing_scope = missing_scope


def _safe_error(status, body_bytes):
    """Extract only Dropbox's error_summary / error tag; never echo bodies."""
    summary = ""
    missing_scope = False
    try:
        data = json.loads(body_bytes.decode("utf-8", "replace"))
    except (ValueError, UnicodeDecodeError):
        data = {}
    if isinstance(data, dict):
        if isinstance(data.get("error_summary"), str):
            summary = data["error_summary"]
        error = data.get("error")
        if isinstance(error, dict):
            tag = error.get(".tag")
            if tag == "missing_scope" or "missing_scope" in summary:
                missing_scope = True
                required = error.get("required_scope")
                if isinstance(required, str) and required:
                    summary = f"missing_scope (required: {required})"
            elif not summary and isinstance(tag, str):
                summary = tag
        elif isinstance(error, str) and not summary:
            summary = error
            if error == "missing_scope":
                missing_scope = True
    return DropboxError(status, summary or "no safe error details returned",
                        missing_scope)


def _post_json(url, payload, access_token):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=DROPBOX_REQUEST_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise _safe_error(exc.code, exc.read()) from None
    except urllib.error.URLError as exc:
        raise DropboxError(0, f"network error: {exc.reason}") from None


def get_access_token(app_key, app_secret, refresh_token):
    basic = base64.b64encode(f"{app_key}:{app_secret}".encode()).decode()
    request = urllib.request.Request(
        OAUTH_TOKEN_URL,
        data=urllib.parse.urlencode(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
        ).encode("utf-8"),
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=DROPBOX_REQUEST_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise _safe_error(exc.code, exc.read()) from None
    except urllib.error.URLError as exc:
        raise DropboxError(0, f"network error: {exc.reason}") from None
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        raise DropboxError(0, "Dropbox returned no access_token; "
                              "response body suppressed")
    return token


def list_app_folder(access_token):
    entries = []
    data = _post_json(
        f"{API_BASE}/files/list_folder",
        {"path": "", "recursive": False, "include_deleted": False,
         "limit": DROPBOX_LIST_FOLDER_LIMIT},
        access_token,
    )
    while True:
        entries.extend(data.get("entries") or [])
        if not data.get("has_more"):
            return entries
        data = _post_json(
            f"{API_BASE}/files/list_folder/continue",
            {"cursor": data.get("cursor")},
            access_token,
        )


def delete_entry(access_token, entry):
    payload = {"path": entry.path}
    if entry.rev:
        payload["parent_rev"] = entry.rev
    _post_json(f"{API_BASE}/files/delete_v2", payload, access_token)


# --- Main -------------------------------------------------------------------

def _fmt_bytes(num):
    bytes_per_mebibyte = BYTES_PER_KIBIBYTE * BYTES_PER_KIBIBYTE
    if num >= bytes_per_mebibyte:
        return f"{num / bytes_per_mebibyte:.2f} MiB"
    if num >= BYTES_PER_KIBIBYTE:
        return f"{num / BYTES_PER_KIBIBYTE:.2f} KiB"
    return f"{num} bytes"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would be deleted, delete nothing")
    parser.add_argument("--just-uploaded", default="",
                        help="filename uploaded by this local backup run")
    parser.add_argument("--check-sha12", default="",
                        help="only check whether a bundle for this "
                             "12-char commit SHA already exists; exit "
                             "0 if yes, 10 if no, and change nothing")
    args = parser.parse_args(argv)

    secrets = {}
    for name in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET",
                 "DROPBOX_REFRESH_TOKEN"):
        secrets[name] = os.environ.get(name, "")
        if not secrets[name]:
            print(f"ERROR: Required Dropbox credential {name} is not "
                  "set in the environment or the local .env file.")
            return 1

    try:
        token = get_access_token(secrets["DROPBOX_APP_KEY"],
                                 secrets["DROPBOX_APP_SECRET"],
                                 secrets["DROPBOX_REFRESH_TOKEN"])
        raw_entries = list_app_folder(token)
    except DropboxError as exc:
        print(f"ERROR: Dropbox backup could not list the app folder "
              f"(HTTP {exc.status}): {exc.summary}")
        if exc.missing_scope:
            print("ERROR: The Dropbox app needs the files.metadata.read "
                  "scope for retention. In the Dropbox App Console, open "
                  "your backup app > Permissions, tick "
                  "files.metadata.read (keep files.content.write), save, "
                  "then re-authorize the app with token_access_type=offline "
                  "and update DROPBOX_REFRESH_TOKEN in the local .env.")
        return 1

    parsed, ignored = [], 0
    for raw in raw_entries:
        entry = parse_entry(raw)
        if entry is None:
            ignored += 1
        else:
            parsed.append(entry)

    if args.check_sha12:
        existing = newest_bundle_for_sha(parsed, args.check_sha12)
        if existing is not None:
            print(f"Commit {args.check_sha12} is already backed up as "
                  f"{existing.name}; skipping duplicate upload.")
            return CHECK_EXIT_ALREADY_BACKED_UP
        print(f"No bundle for commit {args.check_sha12} yet; "
              "backing up now.")
        return CHECK_EXIT_NOT_BACKED_UP

    now = datetime.now(timezone.utc)
    keep, delete = select_retention(parsed, now=now,
                                    just_uploaded=args.just_uploaded or None)
    total_before = sum(e.size for e in parsed)
    total_after = sum(e.size for e in keep)

    lines = [
        f"Dropbox retention: {len(parsed)} bundle(s), "
        f"{_fmt_bytes(total_before)} before; keeping {len(keep)} "
        f"({_fmt_bytes(total_after)}), "
        f"{'would delete' if args.dry_run else 'deleting'} {len(delete)}."
    ]
    if ignored:
        lines.append(f"Ignored {ignored} non-bundle item(s); "
                     "retention never touches them.")
    for entry in keep:
        lines.append(f"  keep   {entry.name} "
                     f"[{', '.join(entry.reasons)}]")
    for entry in delete:
        lines.append(f"  {'would delete' if args.dry_run else 'delete'} "
                     f"{entry.name}")
    if len(keep) > MAX_BACKUPS or total_after > MAX_TOTAL_BYTES:
        lines.append("WARNING: Kept backups exceed a hard cap because "
                     "newest/pinned backups are never auto-deleted; "
                     "review the pinned list.")
    for line in lines:
        print(line)

    if args.dry_run:
        return 0

    failures = 0
    for entry in delete:
        try:
            delete_entry(token, entry)
        except DropboxError as exc:
            failures += 1
            print(f"ERROR: Could not delete {entry.name} "
                  f"(HTTP {exc.status}): {exc.summary}")
    if failures:
        print(f"ERROR: Retention deleted "
              f"{len(delete) - failures} of {len(delete)} bundle(s); "
              "the backup upload itself already succeeded.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
