# 🎯 Opportunity Radar — Multi-Sector Niche Research

> A portable, zero-cost, low-supervision autonomous radar designed to discover unsaturated e-commerce niche opportunities for **Facebook Ads** and high-leverage **AI/Tech advancements**. Runs locally on any PC (Windows, macOS, Linux) with your own keys, on a daily local schedule if you want it automatic (see below).

---

## ⚡ Key Highlights

- **Zero-Cost & Free-Tier First**: Leverages free public data feeds (Reddit RSS, Google Trends RSS, Hacker News API, Product Hunt Atom, GitHub Trending, Wikipedia pageviews, YouTube Data API) plus the official Meta Ads Library API when configured and public Ad Library links for manual research.
- **Dual AI Scoring with Fallback**: Primary scoring via **Google AI Studio (Gemini)** with automatic fallback to **OpenRouter** and an offline deterministic rule-based engine.
- **Target Google Sheet Synchronization**: Automatically appends scored opportunities to the Google Sheet configured via the `GOOGLE_SHEET_ID` environment variable (no personal sheet ID is stored in this public repository).
- **Daily Alert Digests**: Automated HTML & Plain-Text daily email digests with color-coded opportunity scores, hook angles, and direct competitor links.
- **Dry-Run & Mock Test Mode**: Safe offline verification without spending API quota, sending emails, or writing to live sheets.

---

## 🌐 What Is (and Is Not) in This Public Repository

This public repository is the only copy of the codebase, and anyone can run
their own copy with **their own** API keys and **their own** Google Sheet
(see Quickstart below).

**In this repository:** the pipeline code, tests, documentation, generic
defaults, placeholder configuration (`.env.example`), the local-run and
local-backup scripts, a manual dry-run-by-default radar workflow, and
the CI test workflow. Those two are the only GitHub workflows; nothing
here is scheduled on GitHub.

**Not in this repository:** the owner's Google Sheet ID or link, Gemini /
OpenRouter API keys, Google service-account JSON, email credentials,
Dropbox credentials, gathered signals, signal-cache state (`data/cache/`,
gitignored), run output (`output/`, gitignored), or live results. Signal
collection, AI analysis, and sheet appends all happen on the owner's own
machine; only the cache mechanism (code) is public, never the state. The cache
stores structured identity/momentum metadata only — never raw titles,
bodies, or URLs — pruned after `SIGNAL_CACHE_RETENTION_DAYS` (default
90) and capped at `SIGNAL_CACHE_MAX_ENTRIES` (default 5000), so it
stays small. Its backend is selectable with `SIGNAL_CACHE_BACKEND`:
`file` (default) keeps state in the local gitignored
`data/cache/signal_state.json`, while `sheets` keeps it in a
machine-owned `SignalState` tab of the configured Google Sheet — the
backend the local production runner uses, so production state lives in
the owner's own sheet and the local cache file stays disposable. 
The `SignalState` tab is created on the first live run, carries warning-only protection, 
and must not be edited or sorted manually; dry-runs read it but never write it, 
and a failed read disables saving for that run rather than overwriting
stored state. Switching from `file` to `sheets` seeds the tab from the
existing cache file on the first live run if that file is present, so
momentum history carries over.
The development clone's local cache is disposable and is not the
production cache. The owner's code/history backup to Dropbox also
runs locally on the owner's computer (daily Windows Task Scheduler
task, credentials in the gitignored `.env`) — not in GitHub Actions —
and never contains signals, results, or secrets. The owner's
scheduled live runs execute
locally on the owner's Windows PC, from a dedicated production
worktree checked out on `main` (separate from the development clone),
via Windows Task Scheduler and `scripts/run-local.ps1` — so merging
to `main` is what deploys a change to the next local run. Your copy
works the same way with your own secrets in a gitignored `.env` and
`credentials.json`.

---

## 📊 Google Sheet Log Columns (11 Target Columns Across Two Tabs)

Opportunities are automatically routed into two separate tabs — **`FacebookAd`** (Facebook Ads track) and **`Tech`** (AI/Tech track) — so the `Track` column is omitted. Each tab uses a structured Google Sheets table with 11 columns:

| # | Column Name | Description & Scale |
|---|---|---|
| 1 | `Date Found` | Detection date (`YYYY-MM-DD`) |
| 2 | `Opportunity / Trend Title` | High-impact, concise opportunity name |
| 3 | `Target Vertical` | Niche category (e.g. *Sleep & Wellness DTC*, *AI Marketing SaaS*) |
| 4 | `Demand Score (1-10)` | Consumer search volume, buyer urgency, viral interest (1 to 10) |
| 5 | `Saturation Score (1-10)` | Existing competitor density and ad fatigue in Meta Ad Library (1 to 10) |
| 6 | `Net Opportunity Score` | High demand + low saturation: $\\text{clamp}(1.0, 10.0, \\text{round}(1.3 \\times \\text{Demand} - 0.7 \\times \\text{Saturation}, 1))$ |
| 7 | `Why It's Unsaturated (Market Gap)` | Explains why incumbents are vulnerable (outdated creative, wrong avatar, poor hooks) |
| 8 | `Actionable Angle / Execution` | Concrete 3-second video hook, ad script idea, offer structure, or MVP |
| 9 | `Source & Signal Link` | Direct link to Reddit thread, Google Trends graph, or Meta Ad Library |
| 10 | `Alert Sent` | `Yes` / `No` / `Pending` |
| 11 | `Status` | Workflow status: `New`, `Reviewed`, `Testing`, `Ignored` |

---

## 📁 Repository Structure

```
Opportunity-Radar/
├── .github/workflows/       # Manual radar + CI test workflows only (nothing scheduled)
├── .env.example             # Placeholder config — copy to .env with your own values
├── config/                 # Centralized configuration
├── data/                   # Offline mock signal dataset
├── output/                 # Local previews (gitignored)
├── src/                    # Scrapers, scoring, Sheets, alerting
├── scripts/                # Local radar runner, local Dropbox backup + Task Scheduler registration
├── AGENTS.md               # Authoritative workflow rules for IDEs & AI assistants
├── CLAUDE.md / GEMINI.md   # One-line bridges to AGENTS.md
├── context.md              # Portable project context & verified state
├── .gitignore
├── requirements.txt
├── main.py                 # Production CLI entrypoint
└── run_test.py             # Offline verification command
```

---

## 🚀 Quickstart & Local Setup

### 1. Clone & Set Up Python Environment

```bash
git clone https://github.com/inflowRise/Opportunity-Radar.git
cd Opportunity-Radar
python -m venv .venv

# Windows
.venv\\Scripts\\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Get Your Own API Key and Google Sheet

You supply your own credentials; nothing personal is stored in this
repository, and no key or sheet from the owner is needed (or available).

1. **AI key:** create a Gemini API key in
   [Google AI Studio](https://aistudio.google.com/apikey)
   (an OpenRouter key works as an alternative/fallback). Without either
   key, scoring falls back to the offline mock scorer.
2. **Your Google Sheet:** create a blank spreadsheet in your own Google
   account. Its ID is the part of the URL between `/d/` and `/edit`.
   You do not need to create tabs or headers: the `FacebookAd` and
   `Tech` tabs and their 11-column header rows are created
   automatically on the first live run if they are missing.
3. **Service account:** in [Google Cloud Console](https://console.cloud.google.com/),
   create (or reuse) a project, enable the **Google Sheets API** and
   **Google Drive API**, create a service account, and download a JSON
   key for it. Save that file as `credentials.json` in the project root
   (it is gitignored — never commit it).
4. **Share the sheet:** share your spreadsheet with the service
   account's `client_email` address (inside `credentials.json`) as
   **Editor**. Without this step the run cannot write to your sheet.

### 3. Configure Environment (`.env`)

Copy the placeholder template and fill in your own values:

```bash
cp .env.example .env   # Windows: copy .env.example .env
```

Then edit `.env` — at minimum `GEMINI_API_KEY` (or
`OPENROUTER_API_KEY`) and `GOOGLE_SHEET_ID`. Email digest settings
(`SMTP_*`, `EMAIL_FROM`, `EMAIL_TO`) are optional; leave them unset to
skip email. Optional source-selection settings also live in `.env` and
fall back to named defaults in `config/constants.py` /
`config/settings.py`: `FACEBOOK_ADS_SUBREDDITS`,
`REDDIT_POSTS_PER_SUBREDDIT`, `GOOGLE_TRENDS_GEO`,
`GOOGLE_TRENDS_SIGNAL_LIMIT`, `HACKER_NEWS_SIGNAL_LIMIT`,
`PRODUCT_HUNT_SIGNAL_LIMIT`, `GITHUB_TRENDING_SIGNAL_LIMIT`,
`WIKIPEDIA_SEED_ARTICLES`, `WIKIPEDIA_PROJECT`, `WIKIPEDIA_SIGNAL_LIMIT`,
`YOUTUBE_API_KEY` (optional; the YouTube source is skipped without it),
`YOUTUBE_SEED_KEYWORDS`, `YOUTUBE_REGION_CODE`, `YOUTUBE_SIGNAL_LIMIT`,
`YOUTUBE_RESULTS_PER_KEYWORD`, `YOUTUBE_LOOKBACK_DAYS`,
`META_ACCESS_TOKEN`, `META_API_VERSION`, `META_AD_LIBRARY_COUNTRY`,
and `META_AD_LIBRARY_SEED_KEYWORDS`.

#### Meta Ads Library API (optional)

The Meta source uses the official `/{version}/ads_archive` Graph API
endpoint. To enable measured Meta data locally:

1. Follow Meta's Ad Library API setup and obtain a valid access token
   authorized for the Ads Library API.
2. Put the token only in your gitignored `.env`:

```env
META_ACCESS_TOKEN=your_meta_access_token
META_API_VERSION=v27.0
META_AD_LIBRARY_COUNTRY=US
META_AD_LIBRARY_SEED_KEYWORDS=pain relief patch,posture corrector
```

`META_API_VERSION` defaults to `v27.0` and can be overridden for a
documented Meta API version. `META_AD_LIBRARY_COUNTRY` and
`META_AD_LIBRARY_SEED_KEYWORDS` remain configurable. Never commit a real
access token.

Without `META_ACCESS_TOKEN`, the scraper keeps public Ad Library links
available for manual research, but those records are marked
`api_measured=false` and are excluded from niche scoring. Failed API
requests are also public-link-only; they are never converted into
successful measurements.

Meta's Ads Archive API has an important geographic limitation: commercial
ads that did not reach any EU location are not returned by the API, except
for social issues, elections and politics ads. Therefore the integration
does not claim complete commercial advertising coverage for the USA, UK,
Bangladesh or any other country. The limitation is included in signal
metadata and descriptive text.

Measured Meta signals support saturation and competitor research only.
They summarize active ad samples, advertiser diversity, creative
variation, available ad copy/titles/delivery dates and publisher
platforms. They do not claim spend, impressions, conversions or
profitability. A successful zero-result response is also not proof of low
competition.

> **Google Service Account Note:** For local runs, keep your
> service-account JSON in the gitignored `credentials.json` file. For
> GitHub Actions, store its entire contents in the
> `GOOGLE_SERVICE_ACCOUNT_JSON` repository secret instead. Never commit
> or share `.env` or `credentials.json`.

---

## 🧪 Single Local Test Command

Run the offline end-to-end test without spending API credits, writing to the live Google Sheet, or sending emails:

```bash
python run_test.py
```

This checks mock signal ingestion, opportunity scoring, the Google Sheets schema, mock sheet output, and email digest rendering.

## 🖥️ Running the Production CLI

Safe live-source scan (does not write to the live Sheet or send the digest):

```bash
python main.py --dry-run
python main.py --dry-run --track facebook_ads --limit 10
python main.py --dry-run --track ai_tech --limit 10
```

Live production run (writes to the configured Sheet and sends the digest):

```bash
python main.py --live
```

---

## ⚙️ Scheduling: Local Production Run

The owner's daily live run executes **locally on Windows**, not in
CI. Using a CI service as a scheduled production runner is outside
what those platforms are intended for, so this project does not do
it — and neither should your copy. There is no GitHub workflow that runs the radar pipeline; `.github/workflows/test.yml` is CI verification only.

Local production setup (Windows):

1. Keep development in your normal clone on `develop`. Create a
   separate production worktree checked out on `main`, for example
   next to the development clone:

   ```powershell
   git worktree add ..\Opportunity-Radar-prod main
   ```

2. Copy your gitignored `.env` and `credentials.json` from the
   development clone into the production worktree. Never commit
   them. In that `.env`, the production runner forces
   `SIGNAL_CACHE_BACKEND=sheets`, so signal state lives in the
   machine-owned `SignalState` tab of your Google Sheet (created on
   the first live run; do not edit it manually).
3. Verify with a dry-run — this reads state but writes nothing:

   ```powershell
   cd ..\Opportunity-Radar-prod
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-local.ps1 -DryRun
   ```

4. Register the daily schedule (12:00 local time by default):

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-local-task.ps1
   ```

   The task wakes the PC from sleep, catches up once if the PC was
   off at the scheduled time, never overlaps itself, and does not
   auto-restart after a failure (check the log under `logs/`
   before re-running, so rows are never appended twice). It runs
   only while you are logged on, and a fully shut-down PC cannot
   be woken — the catch-up run happens when you next turn it on.

`scripts/run-local.ps1` refuses a dirty tree or a non-`main` branch
for live runs, fast-forward pulls `origin/main`, creates `.venv` if
needed, reinstalls dependencies only when `requirements.txt`
changes, holds an exclusive lock, logs to `logs/`, and stops a hung
run after 30 minutes. It also runs live at most once per calendar
day: a successful live run records its date under `logs/`, so a
missed-start catch-up earlier in the day is not followed by a second
append at the normal trigger time. A failed run records nothing, so
a same-day retry still works, dry-runs are never blocked, and
`-Live -Force` is the deliberate same-day re-run escape hatch.

On macOS/Linux, schedule `python main.py --live` with cron or
launchd from a `main` checkout, with `SIGNAL_CACHE_BACKEND=sheets`
in your `.env`. If you later outgrow a home PC, move the job to a
service intended for scheduled workloads (for example Google Cloud
Run Jobs) with your own keys — not to a CI scheduler.

Never put credentials in source files, commits, issues, or pull
requests.

> **Fork note — Dropbox backup:** the backup runs on your own
> computer, not GitHub Actions, so a fork triggers nothing. To use it,
> create your own Dropbox app (App folder access,
> `files.content.write` + `files.metadata.read`, offline refresh
> token), put `DROPBOX_APP_KEY` / `DROPBOX_APP_SECRET` /
> `DROPBOX_REFRESH_TOKEN` in your gitignored `.env`, and register the
> daily task with `scripts/register-backup-task.ps1` (see below).

---

## 🔐 Git Branching, Backups & Safe AI-Assisted Changes

> **AI agents and IDE assistants:** [`AGENTS.md`](AGENTS.md) is the authoritative workflow instruction for this repository — work on `develop` first, test, and merge to `main` only via pull request after tests pass and the owner approves. It was added on **2026-12-15** (PR #5, merged to `main` at `c681482`; `develop` back-synced by PR #6), with one-line `CLAUDE.md` / `GEMINI.md` bridges so every IDE and AI tool loads the same rules.

The repository uses the following branch roles:

| Branch | Purpose | Rule |
|---|---|---|
| `main` | Stable, recoverable baseline | Keep production-ready; avoid routine direct edits |
| `develop` | Integration branch for ongoing work | AI agents and local development should make and test changes here first |

Only `main` and `develop` are kept as long-lived branches. The original safeguards checkpoint commit `bb2f7426511c02d0f43ed9d76f6ecf7b5cb4c04a` (2026-12-14) remains in `main`'s history and in the verified Dropbox bundle; its temporary `backup/main-2026-12-14` branch was deleted on 2026-12-15 by owner decision after the independent backup and restore drill were verified. Short-lived feature branches are deleted after merging.

### Standard development workflow

1. Fetch the latest remote branches before starting work.
2. Make changes on `develop` or on a short-lived feature branch created from `develop`; do not make routine changes directly on `main`.
3. Run `python run_test.py` and any relevant targeted checks before considering a change complete.
4. Review the diff and commit with a descriptive message.
5. Use a pull request to move tested changes into `main`, and merge it only with the owner's explicit approval after required checks pass; protection is intended to govern the route to `main`, not prevent approved AI-assisted releases.

### Main branch protection — enabled

A branch protection rule for `main` was created in GitHub on **2026-12-15** and **re-verified read-only in the GitHub settings UI on 2026-12-15 evening**: the saved `main` rule still applies to one branch with these options enabled:

- Require a pull request before merging.
- Require the GitHub Actions status check named **`test`**, from `.github/workflows/test.yml` (runs `python run_test.py`).
- Require the branch to be up to date before merging.
- Do not allow bypassing the above settings, including by administrators.
- Force pushes are not allowed.
- Branch deletion is not allowed.

No approving review is required. This is a solo-maintained repository, and GitHub does not allow an author to approve their own PR. The repository owner can inspect and explicitly authorize an AI-assisted PR merge after required checks pass.

The manual radar workflow (`run-radar`) is not a required PR check; scheduled live production runs happen locally on the owner's PC (see Scheduling above), not in GitHub Actions.

### Required CI check — verified

The current `.github/workflows/test.yml` on both `main` and `develop`:

- Triggers on pull requests targeting `main` (and legacy `master`).
- Defines the required job with the exact name **`test`**.
- Installs project dependencies on Python 3.11 and runs `python run_test.py`.
- Also runs on pushes to `main` / `master` and supports manual dispatch.

The required status check selected in the branch protection rule is **`test`**, matching the workflow job name. This was re-confirmed in the saved rule on **2026-12-15 evening**: "Require status checks to pass before merging" is enabled with `test` listed under "Status checks that are required".

**PR-triggered validation — passed:** The required `test` job has run and passed on pull requests targeting `main`, including PR #1, PR #2, PR #3, and PR #5 (the `AGENTS.md` addition, merged 2026-12-15 after the PR reported clean with the required check satisfied). The gate is therefore proven end to end, not just configured.

**Force-push and deletion safeguards — Step 6 verified:** In the saved rule, both `Allow force pushes` and `Allow deletions` are unchecked, and "Do not allow bypassing the above settings" is checked, so the rule applies to administrators as well (re-verified 2026-12-15 evening).

**Verification note:** The rule details above were verified in the GitHub settings UI (creation screenshots on 2026-12-15, plus a read-only re-verification of the saved rule that evening). The connected GitHub integration cannot independently read the branch-protection API (403), so do not describe this as API-verified.

To review or change the rule, open [Repository branch settings](https://github.com/inflowRise/Opportunity-Radar/settings/branches).

### Useful commands

```bash
# Refresh remote references
git fetch origin

# Start or update the integration branch
git switch develop
git pull --ff-only origin develop

# Create a focused feature branch when a task is substantial
git switch -c feature/short-description

# After work: test, inspect, commit, and push the current working branch
python run_test.py
git status
git diff
git add -A
git commit -m "Describe the change"
git push -u origin HEAD
```

### Recovery note

The original checkpoint commit is `bb2f7426511c02d0f43ed9d76f6ecf7b5cb4c04a` in `main`'s history. Prefer a reviewed revert or recovery pull request when possible. Resetting and force-pushing `main` rewrites shared history and should be an emergency-only action after checking for newer work.

### Independent automated backup — local process, Dropbox storage

The backup process runs on the owner's own computer, **not GitHub
Actions** (no hosted or self-hosted runner, no Actions secrets, no
GitHub schedule). Windows Task Scheduler task `OpportunityRadarBackup`
runs `scripts/run-backup-local.ps1` daily at **20:15 local time**
(after the 20:00 radar run, while the PC is awake; a missed start
catches up once, never one queued run per missed day) from the
production worktree on `main`. It:

- Fetches `origin/main` and `origin/develop` (failing loudly if the
  fetch fails, so a stale bundle never passes as current), creates a
  Git bundle of `refs/remotes/origin/main`,
  `refs/remotes/origin/develop` and tags, and verifies it before
  upload. The bundle filename records the `origin/main` commit:
  `Facebook-Ad-Niche-<UTC timestamp>-<sha12>-local<UTC timestamp>[-milestone].bundle`.
- Checks Dropbox first and skips the upload when that `main` commit
  is already backed up, so the daily run only uploads when `main`
  has changed. `--force` uploads anyway; `--dry-run` fetches,
  bundles, verifies and reports with no credentials and no Dropbox
  calls; `--check-only` only reports whether `main` is backed up.
- Refreshes a Dropbox access token at runtime and uploads the bundle
  to the Dropbox app folder, then applies retention (below).
  Credentials (`DROPBOX_APP_KEY` / `DROPBOX_APP_SECRET` /
  `DROPBOX_REFRESH_TOKEN`) come from the gitignored `.env` in the
  production worktree, never from the repository.

**Setup:** Dropbox app `GitHub-Backup-1-Niche` uses App folder access
with `files.content.write` + `files.metadata.read`. Put the three
`DROPBOX_*` values in the production worktree's `.env`, then register
the task once from that worktree:
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register-backup-task.ps1`
(it verifies the branch and that the three keys are present, without
printing values). For credential rotation, authorize the same Dropbox
app with OAuth 2 authorization-code flow and
`token_access_type=offline`, then update all three values together in
the local `.env`. Never put their values in the repository or chat.

References: [Dropbox OAuth guide](https://developers.dropbox.com/oauth-guide) and [Dropbox API upload endpoint](https://www.dropbox.com/developers/documentation/http/documentation#files-upload).

**History — earlier GitHub-hosted era (2026-12-15/16):** the backup
originally ran as a GitHub Actions workflow (daily schedule, push and
manual triggers, Actions secrets). That design was retired in favour
of the local process above; a brief self-hosted-runner variant
(2026-12-19) never executed because no runner was online, and its
queued runs were abandoned. The evidence below is from the
GitHub-hosted era and proves the bundle/retention logic the local
script reuses.

**Operational evidence (2026-12-15):** Manual `workflow_dispatch` run [#3 succeeded](https://github.com/inflowRise/Opportunity-Radar/actions/runs/49574424091) on `main` at commit `ebe26948`. The workflow created and verified the Git bundle, and Dropbox accepted `Facebook-Ad-Niche-20261215T152011Z-ebe26948e0fd-run49574424091.bundle` (78,615 bytes). The exact file was independently confirmed in `Apps/GitHub-Backup-1-Niche` (76.77 KB). This verifies a successful end-to-end manual backup.

**Restore drill completed (2026-12-15):** The exact bundle above was downloaded from Dropbox (78,615 bytes; SHA-256 `2c5d172b5ab15c5b30cb34a282b52ff0f5628d317d9338bd31a733e2e3957f21`), passed `git bundle verify` (complete history, 6 refs), and was cloned into a clean isolated directory. Restored `HEAD`/`main` was `ebe26948e0fdbaeb46925e409cba61997eca0a42`, `git fsck --full --strict` was clean, and `python run_test.py` passed in a fresh venv with `requirements.txt` installed. Note: a plain clone checks out `main`; the other bundled refs are recovered with the fetch refspec shown below.

**Trigger validation complete:** Push trigger verified 2026-12-15 — backup run [#4 succeeded](https://github.com/inflowRise/Opportunity-Radar/actions/runs/49585191194) automatically on the push to `main`. Scheduled trigger verified 2026-12-16 — run [#9 succeeded](https://github.com/inflowRise/Opportunity-Radar/actions/runs/49704790768) via `schedule` on `main` at commit `4812bf4`, starting 02:49 UTC (08:49 Bangladesh time, about 32 minutes after the 02:17 UTC schedule; GitHub schedules can be delayed). Dropbox accepted `Facebook-Ad-Niche-20261216T024933Z-4812bf409e07-run49704790768.bundle` (107,597 bytes), and retention kept 7 bundles (651.03 KiB) and deleted 0. The repository was renamed from `Facebook-Ad-Niche` to `Opportunity-Radar` on 2026-12-15 (old URLs redirect; never reuse the old name). The bundle filename prefix intentionally remains `Facebook-Ad-Niche` because the retention pattern matches it — do not change the prefix without dual-pattern retention first.

#### Backup retention (Dropbox free tier, 2 GB)

So backups cannot fill the 2 GB free-tier account, `scripts/dropbox_retention.py` runs after every successful upload and deletes old bundles from the app folder. A bundle is currently ~85 KB, so this is a guardrail for growth, not an emergency. Policy (owner-approved 2026-12-15):

| Kept | Rule |
|---|---|
| Running / sequential | Latest **14** backups, whatever triggered them |
| Main / milestone versions | Latest **12** milestone backups (newest bundle per milestone commit), plus pinned commits, never auto-deleted |
| Long-term | Newest backup of each of the last **8 ISO weeks** and each of the last **12 months** |
| Hard caps | At most **40 bundles** and **512 MiB** total for this repository (25% of 2 GB); lowest-priority, oldest deleted first |

A backup is a **milestone** (filename suffix `-milestone`) when it lands on `main` with a `v*`/`milestone*` tag, a `feat:`/`feature:`/`release:`/`milestone:` commit subject, or a change of 200+ lines across `src/`, `main.py`, or `config/` — i.e. a big change or feature upgrade, not a docs merge. The local daily run evaluates the same criteria (it is the only backup path), while duplicate-skip still prevents re-uploading an unchanged `main`. The restore-verified `ebe26948e0fd` bundle is pinned. Earlier big versions (`217f4a3` two-tab Sheets schema, `bb2f742` API-first scrapers) live inside every newer bundle's full history, so they need no separate bundle. Only files matching the exact bundle naming pattern are ever deleted, never the newest, just-uploaded, or pinned bundle; deletion uses `delete_v2` with `parent_rev`. `--retention-dry-run` reports deletions without deleting. Retention recognises both `-run<digits>` bundle names from the GitHub-hosted era and `-local<digits>` names from the local backup.

Retention listing uses the `files.metadata.read` Dropbox scope, which Dropbox enables automatically as a dependency of `files.content.write` (grey-checked in the App Console). The existing refresh token already carried it — the retention step verified live on 2026-12-15 and again in the scheduled run on 2026-12-16, with no re-authorization or secret change. `files.content.read` is not needed and stays unticked.

**Backup scope and limitations:** The Git bundle preserves committed Git history for `origin/main`, `origin/develop` and tags. It does not include local untracked/ignored files such as `.env` or `credentials.json`, Dropbox credentials, Google Sheets data, email records, or Git LFS objects. Keep secrets backed up separately and securely. This is a Git repository backup, not a full application/data backup.

To restore from a downloaded bundle:

```bash
git clone Facebook-Ad-Niche-YYYYMMDDTHHMMSSZ-SHA-localYYYYMMDDHHMMSS.bundle Opportunity-Radar
cd Opportunity-Radar
git branch -a
# The bundle carries remote-tracking ref names, so the plain clone
# may warn it looks empty; recover main/develop as local branches:
git fetch origin 'refs/remotes/origin/*:refs/heads/restored/*'
git branch -a
```

---

## 🧭 Development Roadmap

The pipeline now reports normalized evidence clusters, independent-source
corroboration, momentum coverage, discovery-only clusters, negative-evidence
markers, and complete demand-plus-saturation validation in `RadarReport`.
Clusters also expose read-only validation status as `discovery_only`, `partial`,
or `complete`; corroborated topics include their independent-source counts.

The next stage is explicit discovery-versus-validation gates. Scores and
filtering remain unchanged until that behavior is designed and tested.

### Signal-quality review rubric

Before changing scoring or filtering, review a sample of clusters using the
same labels each time. Record one row per cluster with the following fields.

A blank CSV template is available at
`docs/signal-quality-review-template.csv`.

`run_date, topic, usefulness, novelty, commercial_intent, source_independence,
freshness, validation_status, duplicate_concern, notes`

Use these labels:

- `usefulness`: `useful`, `unclear`, or `noise`
- `novelty`: `new`, `known`, or `unclear`
- `commercial_intent`: `clear`, `possible`, or `absent`
- `source_independence`: `independent`, `same_url`, `single_source`, or `unclear`
- `freshness`: `persistent`, `one_day`, `stale`, or `unknown`
- `duplicate_concern`: `none`, `url_duplicate`, `normalized_url_duplicate`, or `topic_duplicate`

Keep the review set outside runtime data and never include raw credentials or
private signal content. Use the labels to evaluate precision at the top of the
report and to decide which diagnostic should change next; do not tune scores
from a single example.

---

## 🔒 Security & Privacy

- Keep `.env`, `credentials.json`, service-account keys, and generated `output/` files out of Git.
- Automation credentials live only in the local gitignored `.env` (radar and Dropbox backup both run on your own computer); never store them in GitHub Actions secrets for this project.
- Do not paste secrets into AI prompts, commits, issues, or pull requests.
- Use dry-run mode during development to avoid unintended live Sheet writes and email sends.
