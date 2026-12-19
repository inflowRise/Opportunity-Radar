#!/usr/bin/env python3
"""Local Dropbox backup of this repository (no GitHub Actions).

Runs on the owner's own computer, normally from the production
worktree via scripts/run-backup-local.ps1 under Windows Task
Scheduler (daily 20:15 local; see scripts/register-backup-task.ps1).
It fetches origin/main and origin/develop, creates and verifies a
Git bundle of those refs plus tags, uploads it to the Dropbox app
folder, and applies the retention policy in
scripts/dropbox_retention.py. Standard library only.

Credentials come from the process environment, falling back to the
gitignored repo-root .env: DROPBOX_APP_KEY, DROPBOX_APP_SECRET and
DROPBOX_REFRESH_TOKEN (your own Dropbox app, App folder access,
files.content.write + files.metadata.read, offline refresh token).
Values are never printed.

Modes:
  (default)          duplicate-check, upload if main changed, retain
  --force            upload even if this main is already backed up
  --dry-run          fetch + bundle + verify + report only; needs no
                     credentials and makes no Dropbox calls
  --check-only       only report whether origin/main is backed up
                     (exit 0 yes, 10 no)
  --retention-dry-run  with a real run, report retention deletions
                     without deleting
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dropbox_retention as retention  # noqa: E402

# --- Named policy values (one source of truth for this script) --------------

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE_NAME = ".env"
CREDENTIAL_NAMES = (
    "DROPBOX_APP_KEY",
    "DROPBOX_APP_SECRET",
    "DROPBOX_REFRESH_TOKEN",
)
REMOTE_NAME = "origin"
MAIN_REF = "refs/remotes/origin/main"
DEVELOP_REF = "refs/remotes/origin/develop"
TAGS_REV_LIST_ARG = "--tags"
SHA12_LENGTH = 12
MILESTONE_CODE_LINE_THRESHOLD = 200
MILESTONE_CODE_PATHS = ("src", "main.py", "config")
MILESTONE_TAG_RE = re.compile(r"^(v[0-9]|milestone[-_/])")
MILESTONE_SUBJECT_RE = re.compile(
    r"^(feat|feature|release|milestone)(\([^)]*\))?!?:", re.IGNORECASE)
BUNDLE_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
LOCAL_RUN_ID_FORMAT = "%Y%m%d%H%M%S"
MILESTONE_SUFFIX = "-milestone"
DROPBOX_CONTENT_HOST = "https://content.dropboxapi.com"
DROPBOX_UPLOAD_URL = f"{DROPBOX_CONTENT_HOST}/2/files/upload"
UPLOAD_TIMEOUT_SECONDS = 300
GIT_TIMEOUT_SECONDS = 300
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_BACKED_UP = retention.CHECK_EXIT_NOT_BACKED_UP


class BackupError(Exception):
    """A backup step failed; the message is safe to print."""


# --- Pure helpers (unit-tested) ----------------------------------------------


def parse_env_text(text):
    """Parse KEY=VALUE lines; comments/blank/malformed lines ignored."""
    values = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_credentials(env=None, env_file=None):
    """DROPBOX_* from the environment, falling back to the .env file.

    Returns a dict; missing/empty values stay empty for the caller to
    report by name (values are never printed anywhere).
    """
    env = os.environ if env is None else env
    env_file = (REPO_ROOT / ENV_FILE_NAME) if env_file is None else env_file
    file_values = {}
    if Path(env_file).is_file():
        file_values = parse_env_text(
            Path(env_file).read_text(encoding="utf-8", errors="replace"))
    credentials = {}
    for name in CREDENTIAL_NAMES:
        credentials[name] = (env.get(name) or file_values.get(name) or "")
    return credentials


def build_bundle_filename(now, sha12, milestone):
    """Local bundle name; matches retention.BUNDLE_RE (round-trips)."""
    timestamp = now.strftime(BUNDLE_TIMESTAMP_FORMAT)
    local_run_id = now.strftime(LOCAL_RUN_ID_FORMAT)
    suffix = MILESTONE_SUFFIX if milestone else ""
    return (f"{retention.BUNDLE_FILENAME_PREFIX}-{timestamp}-{sha12}"
            f"-local{local_run_id}{suffix}.bundle")


def milestone_from_tags(tags):
    return any(MILESTONE_TAG_RE.match(tag.strip()) for tag in tags)


def milestone_from_subjects(subjects):
    return any(MILESTONE_SUBJECT_RE.match(subject.strip())
               for subject in subjects)


def changed_lines_from_numstat(numstat_text):
    """Sum added+deleted from `git diff --numstat` output ('-' = binary)."""
    total = 0
    for line in numstat_text.splitlines():
        fields = line.split("\t")
        if len(fields) < 2:
            continue
        for field in fields[:2]:
            if field.isdigit():
                total += int(field)
    return total


def milestone_reason(tags, subjects, changed_code_lines):
    """Why this main earns the -milestone suffix, or '' if it does not."""
    if milestone_from_tags(tags):
        return "version/milestone tag on origin/main"
    if milestone_from_subjects(subjects):
        return "feat/release/milestone commit subject"
    if changed_code_lines >= MILESTONE_CODE_LINE_THRESHOLD:
        return (f"{changed_code_lines} changed lines in "
                f"{'/'.join(MILESTONE_CODE_PATHS)}")
    return ""


def select_bundle_refs(existing_refs):
    """Bundle rev-list args: main (required), develop if present, tags."""
    if MAIN_REF not in existing_refs:
        raise BackupError(f"{MAIN_REF} not found after fetch; "
                          "refusing to bundle without origin/main.")
    refs = [MAIN_REF]
    if DEVELOP_REF in existing_refs:
        refs.append(DEVELOP_REF)
    refs.append(TAGS_REV_LIST_ARG)
    return refs


def should_skip_upload(existing_entry, force):
    """Duplicate-skip decision: skip only if backed up and not forced."""
    return existing_entry is not None and not force


# --- Git ---------------------------------------------------------------------


def run_git(args, check=True):
    result = subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True,
        timeout=GIT_TIMEOUT_SECONDS)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise BackupError(f"git {' '.join(args)} failed "
                          f"(exit {result.returncode}): {detail}")
    return result


def fetch_refs():
    """Fetch origin/main (+tags) and origin/develop.

    A failed main fetch is fatal: a stale bundle must not silently
    pass as current. A failed develop fetch only drops develop from
    the bundle (it may not exist on the remote), with a warning, and
    any stale local origin/develop is then excluded.
    """
    run_git(["fetch", REMOTE_NAME,
             f"+refs/heads/main:{MAIN_REF}", TAGS_REV_LIST_ARG])
    develop_result = run_git(
        ["fetch", REMOTE_NAME, f"+refs/heads/develop:{DEVELOP_REF}"],
        check=False)
    develop_fetched = develop_result.returncode == 0
    if not develop_fetched:
        print("WARNING: could not fetch origin/develop (it may not "
              "exist); bundling origin/main and tags only.")
    return develop_fetched


def existing_refs(develop_fetched):
    refs = set()
    for ref in (MAIN_REF, DEVELOP_REF):
        if ref == DEVELOP_REF and not develop_fetched:
            continue
        if run_git(["rev-parse", "--verify", "--quiet", ref],
                   check=False).returncode == 0:
            refs.add(ref)
    return refs


def main_commit():
    return run_git(["rev-parse", MAIN_REF]).stdout.strip()


def evaluate_milestone():
    tags = run_git(["tag", "--points-at", MAIN_REF]).stdout.splitlines()
    subjects = run_git(
        ["log", "-1", "--format=%s", MAIN_REF]).stdout.splitlines()
    if run_git(["rev-parse", "--verify", "--quiet", f"{MAIN_REF}^2"],
               check=False).returncode == 0:
        subjects += run_git(
            ["log", "--format=%s",
             f"{MAIN_REF}^1..{MAIN_REF}^2"]).stdout.splitlines()
    changed_code_lines = 0
    if run_git(["rev-parse", "--verify", "--quiet", f"{MAIN_REF}^"],
               check=False).returncode == 0:
        numstat = run_git(
            ["diff", "--numstat", f"{MAIN_REF}^", MAIN_REF, "--",
             *MILESTONE_CODE_PATHS]).stdout
        changed_code_lines = changed_lines_from_numstat(numstat)
    return milestone_reason(tags, subjects, changed_code_lines)


def create_bundle(bundle_path, refs):
    run_git(["bundle", "create", str(bundle_path), *refs])
    run_git(["bundle", "verify", str(bundle_path)])


# --- Dropbox -----------------------------------------------------------------


def require_credentials(credentials):
    missing = [name for name in CREDENTIAL_NAMES if not credentials[name]]
    if missing:
        raise BackupError(
            "Missing Dropbox credential(s): " + ", ".join(missing) +
            ". Set them in the environment or the gitignored .env "
            "in the production worktree (never commit them).")


def access_token(credentials):
    try:
        return retention.get_access_token(
            credentials["DROPBOX_APP_KEY"],
            credentials["DROPBOX_APP_SECRET"],
            credentials["DROPBOX_REFRESH_TOKEN"])
    except retention.DropboxError as exc:
        raise BackupError(
            f"Dropbox token request failed (HTTP {exc.status}): "
            f"{exc.summary}") from None


def list_bundle_entries(token):
    try:
        raw_entries = retention.list_app_folder(token)
    except retention.DropboxError as exc:
        raise BackupError(
            f"Dropbox could not list the app folder "
            f"(HTTP {exc.status}): {exc.summary}") from None
    parsed = [retention.parse_entry(raw) for raw in raw_entries]
    return [entry for entry in parsed if entry is not None]


def upload_bundle(token, bundle_path, filename):
    api_arg = json.dumps({
        "path": "/" + filename,
        "mode": "add",
        "autorename": False,
        "mute": True,
    })
    request = urllib.request.Request(
        DROPBOX_UPLOAD_URL,
        data=Path(bundle_path).read_bytes(),
        headers={
            "Authorization": f"Bearer {token}",
            "Dropbox-API-Arg": api_arg,
            "Content-Type": "application/octet-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(
                request, timeout=UPLOAD_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error = retention._safe_error(exc.code, exc.read())
        raise BackupError(f"Dropbox upload failed (HTTP {error.status}): "
                          f"{error.summary}") from None
    except urllib.error.URLError as exc:
        raise BackupError(f"Dropbox upload failed: network error: "
                          f"{exc.reason}") from None
    name = data.get("name") if isinstance(data, dict) else None
    size = data.get("size") if isinstance(data, dict) else None
    print(f"Dropbox accepted upload: {name or filename} "
          f"({size if size is not None else '?'} bytes)")


def run_retention(token, just_uploaded, dry_run):
    """Apply retention after a successful upload; raise on failure."""
    entries = list_bundle_entries(token)
    keep, delete = retention.select_retention(
        entries, now=datetime.now(timezone.utc),
        just_uploaded=just_uploaded)
    action = "would delete" if dry_run else "deleting"
    print(f"Dropbox retention: {len(entries)} bundle(s); keeping "
          f"{len(keep)}, {action} {len(delete)}.")
    for entry in delete:
        print(f"  {action} {entry.name}")
    if dry_run:
        return
    failures = 0
    for entry in delete:
        try:
            retention.delete_entry(token, entry)
        except retention.DropboxError as exc:
            failures += 1
            print(f"ERROR: Could not delete {entry.name} "
                  f"(HTTP {exc.status}): {exc.summary}")
    if failures:
        raise BackupError(
            f"Retention deleted {len(delete) - failures} of "
            f"{len(delete)} bundle(s); the backup upload itself "
            "already succeeded.")


# --- Main --------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true",
                        help="upload even if origin/main is already "
                             "backed up")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch, bundle and verify only; no "
                             "credentials needed, no Dropbox calls")
    parser.add_argument("--check-only", action="store_true",
                        help="only report whether origin/main is "
                             "already backed up (exit 0 yes, 10 no)")
    parser.add_argument("--retention-dry-run", action="store_true",
                        help="report retention deletions without "
                             "deleting")
    args = parser.parse_args(argv)
    if args.dry_run and args.check_only:
        parser.error("--dry-run and --check-only cannot be combined")

    try:
        develop_fetched = fetch_refs()
        refs = select_bundle_refs(existing_refs(develop_fetched))
        commit = main_commit()
        sha12 = commit[:SHA12_LENGTH]
        reason = evaluate_milestone()
        now = datetime.now(timezone.utc)
        filename = build_bundle_filename(now, sha12, bool(reason))
        print(f"origin/main: {commit}")
        print(f"Bundle refs: {', '.join(refs)}")
        print(f"Milestone: {'yes (' + reason + ')' if reason else 'no'}")
        print(f"Bundle filename: {filename}")

        if args.dry_run:
            with tempfile.TemporaryDirectory() as temp_dir:
                bundle_path = Path(temp_dir) / filename
                create_bundle(bundle_path, refs)
                size = bundle_path.stat().st_size
            print(f"Dry run: bundle created and verified "
                  f"({size} bytes); nothing uploaded, temp bundle "
                  "deleted.")
            return EXIT_OK

        credentials = load_credentials()
        require_credentials(credentials)
        token = access_token(credentials)

        existing = None
        try:
            existing = retention.newest_bundle_for_sha(
                list_bundle_entries(token), sha12)
        except BackupError:
            if args.check_only:
                raise
            # A failed duplicate check must not lose a backup: upload
            # anyway (a rare duplicate beats a missing backup).
            print("WARNING: duplicate check failed; backing up anyway.")

        if args.check_only:
            if existing is not None:
                print(f"Commit {sha12} is already backed up as "
                      f"{existing.name}.")
                return EXIT_OK
            print(f"No bundle for commit {sha12} yet.")
            return EXIT_NOT_BACKED_UP

        if should_skip_upload(existing, args.force):
            print(f"Commit {sha12} is already backed up as "
                  f"{existing.name}; skipping duplicate upload. "
                  "Pass --force to upload anyway.")
            return EXIT_OK

        with tempfile.TemporaryDirectory() as temp_dir:
            bundle_path = Path(temp_dir) / filename
            create_bundle(bundle_path, refs)
            print(f"Bundle created and verified "
                  f"({bundle_path.stat().st_size} bytes); uploading...")
            upload_bundle(token, bundle_path, filename)
        try:
            run_retention(token, filename, args.retention_dry_run)
        except BackupError as exc:
            # Upload already succeeded; say so before failing.
            print(f"ERROR: {exc}")
            print("The backup upload itself succeeded; only "
                  "retention needs attention.")
            return EXIT_ERROR
        print("Local Dropbox backup finished successfully.")
        return EXIT_OK
    except BackupError as exc:
        print(f"ERROR: {exc}")
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
