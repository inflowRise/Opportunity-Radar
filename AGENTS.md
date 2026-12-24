# Agent Instructions — Opportunity-Radar

These rules apply to every IDE and AI assistant working on this
repository (Antigravity, VS Code, ChatGPT, Muse, Claude, Gemini,
and any similar tool, now or in the future). Read `context.md` for
project state and `README.md` for setup. If any file conflicts with
this one on workflow, this file wins — stop and ask the owner.

For reusable, project-neutral engineering practices, also read
`DEVELOPMENT_PRINCIPLES.md`. These general principles supplement,
but never override, the project-specific rules below.

## Branch policy

- `main` is the stable, protected release branch. Never commit,
  edit, push, force-push, or delete it directly.
- `develop` is the working branch. All development happens here
  first (or on a short-lived feature branch created from `develop`
  for substantial work, merged back into `develop` after testing).
- Only `main` and `develop` are long-lived branches.
- Pushing to `develop` does not require the owner's approval.
  Do the work, test it, push to `develop`, and report what was
  pushed. Ask the owner only in the case of `main` — before
  merging a pull request into `main` — and for the other
  owner-approval items below (deleting a branch, changing
  branch protection or secrets).
- Before merging any pull request, verify its author is
  `inflowRise` and its head repository is
  `inflowRise/Opportunity-Radar`. If the pull request comes
  from a fork or any other author, do not merge or close it:
  stop, report the author and head repository to the owner,
  and proceed only with the owner's explicit approval for
  that specific pull request. When asked to merge `develop`
  into `main`, merge only that internal pull request and
  leave any other open pull requests untouched.
- At session start: `git fetch origin`, switch to `develop`, and
  `git pull --ff-only`. If there are uncommitted changes you did
  not make, stop and report them — never stash, reset, or overwrite
  without the owner's approval.
- Local `main` is a mirror only: update it fast-forward from
  `origin/main`, never check it out to work on it. Always finish a
  session checked out on `develop`.

## Values, variables, and configuration

- Do not scatter hard-coded operational values through code or
  workflows. Give every meaningful value a descriptive name and
  one source of truth.
- Owner or deployment choices that may change without changing
  program logic — tracks, source lists, geography, limits,
  thresholds, model names, sheet and worksheet names, hosts,
  ports, and API versions — belong in `config/settings.py` as
  named, environment-backed settings. Keep any default there;
  workflows should pass environment variables, secrets, or
  repository variables instead of repeating defaults. Secrets
  come only from environment variables or the local gitignored
  `.env`, never from literals in code.
- Fixed policy or domain values — score weights and bounds,
  batch sizes, timeouts, truncation limits, retryable status
  codes, endpoint templates, and track or status labels — belong
  in clearly named `UPPER_SNAKE_CASE` constants in the owning
  module, or in a shared constants module when reused.
- A repeated literal is a signal to extract it. Assign meaningful
  intermediate results to descriptive local variables instead of
  embedding unexplained expressions in larger statements.
- The only exceptions are self-evident, one-off literals where a
  name would add no clarity, such as `0` or `1`, simple indexes
  or formatting, protocol syntax, and test fixture data. If a
  value is reused, tunable, policy-bearing, or not obvious from
  context, name it.
- When editing code, extract in-scope magic numbers and strings
  when the change is behavior-preserving. Do not launch an
  unrelated sweeping refactor; report larger cleanup separately
  for the owner's approval.
- Before finishing, review the diff for new magic numbers,
  magic strings, and duplicated defaults. Remove them or be able
  to justify why each remaining literal is self-evident.

## Testing and release

- Run `python run_test.py` (plus any relevant targeted checks)
  before considering a change complete or pushing it.
- Promote to `main` only via a pull request from `develop`, and
  only after the local test and the required GitHub `test` check
  pass.
- Merge that pull request only with the owner's explicit approval.
- After merging, sync `develop` back with `main`, update local
  `main` fast-forward only, and verify both branches.
- Never bypass branch protection, and never change branch
  protection or secrets, or delete a branch, without the owner's
  explicit approval.
- Never commit `.env` files, credentials, or API keys.

## Public code, local production run

- This repository is public and is the only copy of the codebase.
  It contains the code, tests, documentation, generic defaults,
  placeholder configuration (`.env.example`), the local-run
  scripts (`scripts/run-local.ps1`,
  `scripts/register-local-task.ps1`), the local Dropbox backup
  scripts (`scripts/backup_to_dropbox.py`,
  `scripts/dropbox_retention.py`, `scripts/run-backup-local.ps1`,
  `scripts/register-backup-task.ps1`), and the CI test workflow. 
  That is the only GitHub workflow; 
  there is no scheduled GitHub run and no workflow that runs the radar pipeline. 
  The repository backup to Dropbox runs locally on
  the owner's computer (daily 20:15 Windows Task Scheduler task
  from the production worktree, credentials in the gitignored
  `.env`), like the radar production run — never in GitHub
  Actions. It backs up code/history only (origin/main +
  origin/develop + tags), never signals, results, or secrets.
- It does not contain the owner's Google Sheet ID or link, API
  keys, Google service-account JSON, email credentials, Dropbox
  credentials, gathered signals, signal-cache state
  (`data/cache/`), run output (`output/`), or live results.
  Signal collection, AI analysis, sheet appends, and alerts
  happen on the owner's own machine; only the cache mechanism
  (code) is public, never the cache state (data). Production
  signal state lives in the owner's Google Sheet
  (`SignalState` tab) via `SIGNAL_CACHE_BACKEND=sheets`, which
  the local production runner forces; the local cache file is
  disposable development state. The `SignalState` tab is
  machine-owned — never edit, sort, or repurpose it manually —
  dry-runs read state but never write it on either backend, and
  a failed state read must disable saving for that run rather
  than overwrite stored state. Cache state must stay structured
  and bounded: identity and momentum metadata only (never raw
  titles, bodies, URLs, or other noisy scraped content), pruned
  by retention window and hard entry cap so it cannot grow
  bulky. Keep personal values out of this repository: no
  personal Google Sheet IDs/links, account names, email
  addresses, or keys in code, docs, or workflow defaults. Such
  values come only from a local gitignored `.env` /
  `credentials.json`.
- The owner's scheduled live runs execute locally on the
  owner's Windows PC, from a dedicated production worktree
  checked out on `main`, separate from the development clone
  on `develop`. Windows Task Scheduler runs
  `scripts/run-local.ps1 -Live` daily; the script refuses a
  dirty tree or a non-`main` branch, fast-forward pulls
  `origin/main`, holds an exclusive lock, logs under `logs/`,
  forces the sheets cache backend, and runs live at most once
  per calendar day (successful-live-run date marker under
  `logs/`; a missed-start catch-up is never followed by a
  second append the same day, failed runs do not block a
  same-day retry, and `-Live -Force` is the only deliberate
  same-day re-run path). Therefore merging to
  `main` is deploying: the next local scheduled run uses the
  merged code automatically. Changes on `develop` do not
  affect production until merged to `main` with the owner's
  approval. Never run a live production run from the
  development clone.
- Platform intended use (owner rule): use each platform as it
  is intended to be used. In particular, do not use CI
  services (GitHub Actions or similar) as a scheduled
  production runner, do not store application state in CI
  caches/artifacts, and flag any proposal that would violate
  or bend a platform's rules, terms, intended use, or
  fair-use limits before building it. A future move to a
  service intended for scheduled jobs (for example Google
  Cloud Run Jobs) is acceptable; moving the same practice to
  another CI service is not.
- Agents developing locally must never ask for or handle the
  owner's secret values. They do need to design for the local
  production run:
  - If a change adds, renames, or makes required any
    environment variable, secret, worksheet, dependency, or
    runtime assumption, say so explicitly in the report and
    pull request: the owner must update the production
    worktree's `.env` before that change merges to `main`, or
    the scheduled local run will fail or fall back to mock
    behaviour. Update `README.md` and `.env.example` in the
    same change.
  - Code must run on the owner's Windows PC (Python 3.11,
    dependencies from `requirements.txt`) and in the CI test
    workflow: no interactive steps in the pipeline, and no
    reliance on development-clone files.
  - Do not re-add a schedule, live-result artifact upload, or
    personal defaults to the public workflows, and do not move
    the Dropbox backup back into GitHub Actions (hosted or
    self-hosted): it is a local scheduled task. 
    Do not add a workflow that runs the radar pipeline in GitHub Actions, 
    so live findings are not exposed in public logs or artifacts.
- Anyone else must be able to run their own copy with their
  own Gemini/OpenRouter API key, their own Google Sheet and
  service account, and their own optional email settings,
  following `README.md` — locally on a schedule, or on a
  service intended for scheduled jobs. Keep defaults generic
  and examples as placeholders so that path keeps working.
