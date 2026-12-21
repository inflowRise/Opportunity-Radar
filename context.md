# Project Context: Opportunity Radar — Multi-Sector Niche Research

> **Purpose:** Portable working context for future AI/agent sessions and development across PCs. Keep this file free of API keys, credentials, and personal email addresses.

## 1. Project Summary

A portable, zero-cost-first pipeline for discovering emerging, currently under-served **Facebook Ads e-commerce niches** and **AI/Tech opportunities**. It collects public signals, scores opportunities, logs them to track-specific Google Sheet tabs (`FacebookAd` and `Tech`), and can send daily SMTP email digests.

- **Repository:** https://github.com/inflowRise/Opportunity-Radar
- **Default branch:** `main`
- **Python:** 3.11
- **Git author:** Use the local Git identity configured on each PC.

## 2. Branching, Backup & Release Safety

### Branch roles

| Branch | Role | Handling |
|---|---|---|
| `main` | Stable release branch | Avoid routine direct commits; promote reviewed, tested work |
| `develop` | Shared integration branch | Default destination for ongoing local and AI-assisted development |

- Only `main` and `develop` are kept as long-lived branches. Short-lived feature branches are deleted after merging.
- `develop` is created from `main` as the integration branch. Keep it current with deliberate merges; do not reset it casually.
- [`AGENTS.md`](AGENTS.md) is the authoritative workflow instruction for every IDE and AI assistant on this project. Work on `develop` first, run `python run_test.py`, and merge to `main` only via pull request after tests pass and the owner explicitly approves.

### `main` protection

The saved rule pattern is exactly `main` and applies to one branch:

- Require a pull request before merging.
- Require status check **`test`** from `.github/workflows/test.yml` (runs `python run_test.py`).
- Require branches to be up to date before merging.
- Do not allow bypassing the above settings, including by administrators.
- Force pushes are disabled.
- Branch deletion is disabled.
- No approving review is required; this is a solo-maintained repository, and GitHub does not permit self-approval. The owner can inspect and explicitly authorize an AI-assisted PR merge after required checks pass.
- Do not select `run-radar`; it is the scheduled production job, not the PR verification gate.

### Required CI check

The `.github/workflows/test.yml` file on both `main` and `develop` triggers on pull requests targeting `main` / `master`, defines a job named exactly `test`, installs dependencies on Python 3.11, and runs `python run_test.py`. This matches the required `test` status check selected in branch protection.

### Required agent / developer behavior

> [`AGENTS.md`](AGENTS.md) is the authoritative workflow instruction for every IDE and AI assistant on this project; the summary below must stay consistent with it.

1. Inspect `git status` and fetch remote refs before editing.
2. Do not commit routine work directly to `main`.
3. Work on `develop` or create a focused feature branch from `develop`.
4. Run the offline test and relevant targeted checks; inspect the diff before committing.
5. Propose changes to `main` through a PR from `develop`, and merge only with the owner's explicit approval after the local test and the required GitHub `test` check pass. Do not bypass required protections or force-push to `main`.
6. Keep only `main` and `develop` as long-lived branches; delete short-lived branches after merging.

### Local branch setup / sync

```bash
git fetch origin
git switch develop
git pull --ff-only origin develop
```

For a substantial isolated task:

```bash
git switch -c feature/short-description
```

After making and verifying changes:

```bash
python run_test.py
git status
git diff
git add -A
git commit -m "Describe the change"
git push -u origin HEAD
```

### Recovery

Prefer a reviewed revert or recovery PR. 
Resetting `main` and force-pushing rewrites shared history; 
treat that as emergency-only, first checking whether newer commits or work must be preserved.

### Independent automated backup (local process, Dropbox storage)

The backup process runs on the owner's own computer, **not GitHub Actions**:
- Windows Task Scheduler task `OpportunityRadarBackup`, daily **20:15
  local** (after the 20:00 radar run), StartWhenAvailable catch-up
  once (never one queued run per missed day), WakeToRun, battery
  allowed, MultipleInstances IgnoreNew, no restart on failure,
  Interactive/Limited principal, no stored password. Registered by
  `scripts/register-backup-task.ps1` from the production worktree on
  `main`; it checks the three `DROPBOX_*` key names are present and
  non-empty in `.env` without printing values.
- `scripts/run-backup-local.ps1` (lock + timestamped log under
  `logs/`, named timeout, exit-code propagation; real runs refuse a
  non-`main` branch, dry-runs may run from `develop` with a warning)
  runs `scripts/backup_to_dropbox.py` (stdlib only).
- The script fetches `origin/main` + `origin/develop` (fetch failure
  is fatal), bundles `refs/remotes/origin/main`,
  `refs/remotes/origin/develop` and tags, verifies the bundle, skips
  the upload when that `main` sha12 is already on Dropbox
  (`--force` overrides; `--dry-run` needs no credentials and makes
  no Dropbox calls; `--check-only` exits 0/10), uploads to the
  Dropbox app folder root, then applies retention via
  `scripts/dropbox_retention.py` (`--retention-dry-run` reports
  without deleting). Filename:
  `Facebook-Ad-Niche-<UTC>-<sha12>-local<UTC>[-milestone].bundle`;
  milestone criteria are evaluated on the local daily run too.
- Dropbox credentials come from the production worktree's gitignored
  `.env` (`DROPBOX_APP_KEY` / `DROPBOX_APP_SECRET` /
  `DROPBOX_REFRESH_TOKEN`); app `GitHub-Backup-1-Niche`, App folder
  access, scopes `files.content.write` + `files.metadata.read`.

**Recovery / rotation:** If Dropbox authorization must be rotated, authorize the same Dropbox app with OAuth 2 authorization-code flow and `token_access_type=offline`, then update all three values together in the local `.env`. Never expose their values in Git, documentation, logs, screenshots, or chat.

**Backup retention:** `scripts/dropbox_retention.py` keeps the latest 14 sequential backups, the latest 12 milestone backups plus pinned bundles, the newest backup per ISO week for 8 weeks, and the newest per month for 12 months. Hard caps are 40 bundles and 512 MiB.

**Scope:** Git bundle covers committed Git history for `origin/main`, `origin/develop` and tags. It excludes local ignored/untracked files (including `.env` and `credentials.json`), Dropbox credentials, external Google Sheets/email data, and Git LFS objects. Back up those separately and securely. This is not a full application/data backup.

Restore a downloaded bundle with:

```bash
git clone Facebook-Ad-Niche-YYYYMMDDTHHMMSSZ-SHA-localYYYYMMDDHHMMSS.bundle Opportunity-Radar
cd Opportunity-Radar
git branch -a
# The bundle carries remote-tracking ref names, so the plain clone
# may warn it looks empty; recover main/develop as local branches:
git fetch origin 'refs/remotes/origin/*:refs/heads/restored/*'
git branch -a
```


## 3. Multi-PC Development Workflow

The project is developed alternately from two Windows PCs (institution PC and home desktop).

- At session start: `git fetch origin`, then switch to `develop` and pull with `--ff-only`.
- At session end: test, inspect changes, commit, and push the working branch.
- Gitignored / local per PC (never commit):
  - `.env` — API keys and runtime configuration; transfer securely between PCs if required.
  - `credentials.json` — Google Cloud Service Account key.
  - `.venv/` — Python 3.11 virtual environment.
  - `output/` — generated previews and runtime output.

## 4. Architecture & Key Files

### Entrypoints
- `main.py` — CLI supporting `--dry-run`, `--live`, `--mock`, `--track {all,facebook_ads,ai_tech}`, `--send-alert`, and `--limit`.
- `run_test.py` — Offline test using `data/mock_signals.json` and deterministic mock scoring.

### Configuration
- `config/settings.py` — Loads local `.env`; do not store secret values in this context file.
- The Google Sheet ID is deployment-specific: it comes only from the environment (`GOOGLE_SHEET_ID` in the local gitignored `.env`), never from a default in this public repository. Without it, live runs fall back to mock sheet logging. Scheduled live runs with personal keys happen locally on the owner's Windows PC (production worktree on `main`, Windows Task Scheduler, `scripts/run-local.ps1`), not in GitHub Actions — CI is not used as a production scheduler (owner platform-intended-use rule, see `AGENTS.md`).
- Signal-cache backend (`SIGNAL_CACHE_BACKEND`): `file` (default) stores structured state in gitignored `data/cache/signal_state.json`; `sheets` stores it in the machine-owned `SignalState` tab (`GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET`) of the configured sheet; the local production runner forces this backend so production state lives in the sheet and the local cache file stays disposable. Dry-runs read state but never write it; a failed sheets read disables saving for that run instead of overwriting stored state; first sheets live run seeds from an existing cache file if present.

### Pipeline Modules
- `src/models.py` and `src/radar.py` — Data models and pipeline orchestration.
- `src/scrapers/` — Public-signal collectors (Reddit, Google Trends, Hacker News, Product Hunt, GitHub Trending, Wikipedia pageviews, YouTube trends) and the official Meta Ads Archive API integration. The Meta scraper uses `META_ACCESS_TOKEN` when configured; without it, public Ad Library links are manual-research-only and excluded from scoring. Facebook Ads track also runs `wikipedia_pageviews.py` (keyless; seed-article momentum) and `youtube_trends.py` (needs the owner's `YOUTUBE_API_KEY`; dormant without it).
- Reddit collection uses only the public Atom RSS feed. The unauthenticated JSON path is retired because Reddit blocks unauthenticated Data API traffic. Reddit OAuth/Data API code and settings are also retired because this project has no approved OAuth access. RSS has no engagement counts, so missing metrics remain absent. Requests are paced and a rate-limit response with Retry-After stops collection for the run.
- `src/scoring/` — Gemini primary scorer, OpenRouter fallback, and deterministic mock scorer.
- `src/cache.py` — Structured, bounded signal-state cache with file (default) and Google Sheets (`SignalState` tab) backends.
- `src/sheets/` — Google Sheets schema, live client, and mock client.
- `src/alerting/` — Email notifier and optional Telegram / Signal stubs. WhatsApp is intentionally disabled/omitted.

## 5. Environment Variables & Secrets Reference

Keep values out of this file. Relevant variable names include:

- AI: `GEMINI_API_KEY`, `GEMINI_MODEL`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`
- Google Sheets: `GOOGLE_SHEET_ID`, `GOOGLE_SHEET_WORKSHEET`, `GOOGLE_SHEET_FACEBOOK_WORKSHEET`, `GOOGLE_SHEET_TECH_WORKSHEET`, `GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET`, `GOOGLE_SERVICE_ACCOUNT_FILE`, `GOOGLE_SERVICE_ACCOUNT_JSON`
- Signal cache: `SIGNAL_CACHE_BACKEND` (`file` default, or `sheets`), `SIGNAL_CACHE_RETENTION_DAYS`, `SIGNAL_CACHE_MAX_ENTRIES`
- Email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_TO`
- Pipeline: `RADAR_TRACKS`, `MIN_NET_SCORE_ALERT`, `MAX_OPPORTUNITIES_PER_RUN`, `DRY_RUN`, `MOCK_MODE`
- Source selection: `WIKIPEDIA_SEED_ARTICLES`, `WIKIPEDIA_PROJECT`, `WIKIPEDIA_SIGNAL_LIMIT`, `YOUTUBE_API_KEY`, `YOUTUBE_SEED_KEYWORDS`, `YOUTUBE_REGION_CODE`, `YOUTUBE_SIGNAL_LIMIT`, `YOUTUBE_RESULTS_PER_KEYWORD`, `YOUTUBE_LOOKBACK_DAYS`, `FACEBOOK_ADS_SUBREDDITS`, `REDDIT_POSTS_PER_SUBREDDIT`, `GOOGLE_TRENDS_GEO`, `GOOGLE_TRENDS_SIGNAL_LIMIT`, `HACKER_NEWS_SIGNAL_LIMIT`, `PRODUCT_HUNT_SIGNAL_LIMIT`, `GITHUB_TRENDING_SIGNAL_LIMIT`, `META_ACCESS_TOKEN`, `META_API_VERSION`, `META_AD_LIBRARY_COUNTRY`, `META_AD_LIBRARY_SEED_KEYWORDS`
- Named values: owner/deployment choices are environment-backed settings in `config/settings.py`; shared fixed defaults/labels are in `config/constants.py`; module policy values are named constants in the owning module.

Meta Ads Archive API data is supporting saturation/competitor-research evidence,
not demand or profitability evidence. The API does not return commercial ads
that did not reach any EU location (except social issues, elections and politics
ads), so geographic coverage is explicitly marked incomplete for every country.
A successful zero-result response is not proof of low competition. Public
Ad Library links and failed API requests are public-link-only records and are
excluded from niche scoring.

### GitHub Actions
- `.github/workflows/test.yml` — Offline CI verification.
- No GitHub workflow runs the radar pipeline. Scheduled live runs happen locally on the owner's PC from a `main` production worktree (see `AGENTS.md`, "Public code, local production run").
- `scripts/run-local.ps1` — Local production runner (lock, log, fast-forward pull of `main`, sheets cache backend, timeout, once-per-day live guard: a successful live run records its date in `logs/last-successful-live-run.txt` and a later live invocation the same day skips cleanly, so a missed-start catch-up is never followed by a second append that day; failed runs record nothing, dry-runs are unblocked, `-Live -Force` is the deliberate re-run escape hatch). `scripts/register-local-task.ps1` — registers the daily Windows Task Scheduler task (wake from sleep, catch up once if missed regardless of days missed, no overlap, no auto-restart).

## 6. Standard Verification Commands

```powershell
# Offline schema and mock pipeline check
.\\.venv\\Scripts\\python.exe run_test.py

# Live scrapers and scoring without live Sheet writes or email sends
.\\.venv\\Scripts\\python.exe main.py --dry-run
```

Use dry-run for development. A live run may append to the Google Sheet and send email.

## 7. Roadmap

- Improve signal ingestion quality and metadata.
- Add multi-stage AI reasoning and quantitative scoring.
- Cross-validate demand signals across independent sources and measure velocity.
- Improve competitive analysis using Meta Ad Library evidence.
- Explore historical outcome feedback, dashboarding, and email digest UX.

Update this roadmap as implementation decisions are made; distinguish implemented features from ideas.
