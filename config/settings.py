"""Centralized environment-backed deployment configuration.

Operational choices belong here so code and local-run scripts can share one
source of truth.  Defaults remain generic and secrets are loaded only from
the environment or the gitignored local ``.env`` file.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

from config.constants import (
    ALL_TRACKS,
    DATA_DIR_NAME,
    DEFAULT_COUNTRY_CODE,
    DEFAULT_FACEBOOK_ADS_SUBREDDITS,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GITHUB_TRENDING_SIGNAL_LIMIT,
    DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
    DEFAULT_GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET,
    DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
    DEFAULT_GOOGLE_SHEET_WORKSHEET,
    DEFAULT_GOOGLE_TRENDS_SIGNAL_LIMIT,
    DEFAULT_HACKER_NEWS_SIGNAL_LIMIT,
    DEFAULT_MAX_OPPORTUNITIES_PER_RUN,
    DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS,
    DEFAULT_META_API_VERSION,
    DEFAULT_MIN_NET_SCORE_ALERT,
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_PRODUCT_HUNT_SIGNAL_LIMIT,
    DEFAULT_REDDIT_POSTS_PER_SUBREDDIT,
    DEFAULT_SERPAPI_DAILY_LIMIT,
    DEFAULT_SIGNAL_CACHE_BACKEND,
    DEFAULT_SIGNAL_CACHE_MAX_ENTRIES,
    DEFAULT_SIGNAL_CACHE_RETENTION_DAYS,
    DEFAULT_SMTP_HOST,
    DEFAULT_SMTP_PORT,
    DEFAULT_WIKIPEDIA_PROJECT,
    DEFAULT_WIKIPEDIA_SEED_ARTICLES,
    DEFAULT_WIKIPEDIA_SIGNAL_LIMIT,
    DEFAULT_YOUTUBE_LOOKBACK_DAYS,
    DEFAULT_YOUTUBE_RESULTS_PER_KEYWORD,
    DEFAULT_YOUTUBE_SEED_KEYWORDS,
    DEFAULT_YOUTUBE_SIGNAL_LIMIT,
    OUTPUT_DIR_NAME,
)

# Base project paths
BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / OUTPUT_DIR_NAME
DATA_DIR = BASE_DIR / DATA_DIR_NAME
ENV_FILENAME = ".env"
DEFAULT_GOOGLE_SERVICE_ACCOUNT_FILE = "credentials.json"
TRUE_ENV_VALUES = ("true", "1", "yes")

# Auto-load .env if present
load_dotenv(BASE_DIR / ENV_FILENAME)


def _env_str(name: str, default: Optional[str] = None) -> Optional[str]:
    """Return an environment value, treating unset/empty as the default.

    GitHub Actions passes an empty string for an unset secret/variable, so
    empty must not override the named default in this module.
    """
    value = os.getenv(name)
    return default if value in (None, "") else value


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env_str(name)
    if value is None:
        return default
    return value.lower() in TRUE_ENV_VALUES


def _env_int(name: str, default: int) -> int:
    value = _env_str(name)
    return default if value is None else int(value)


def _env_float(name: str, default: float) -> float:
    value = _env_str(name)
    return default if value is None else float(value)


def _parse_csv(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Settings:
    # Environment mode
    dry_run: bool = field(default_factory=lambda: _env_bool("DRY_RUN"))
    mock_mode: bool = field(default_factory=lambda: _env_bool("MOCK_MODE"))

    # Tracks
    radar_tracks_raw: str = field(
        default_factory=lambda: _env_str("RADAR_TRACKS", ",".join(ALL_TRACKS))
    )

    @property
    def tracks(self) -> List[str]:
        return [track.lower() for track in _parse_csv(self.radar_tracks_raw)]

    # Limits and thresholds
    min_net_score_alert: float = field(
        default_factory=lambda: _env_float(
            "MIN_NET_SCORE_ALERT", DEFAULT_MIN_NET_SCORE_ALERT
        )
    )
    max_opportunities_per_run: int = field(
        default_factory=lambda: _env_int(
            "MAX_OPPORTUNITIES_PER_RUN", DEFAULT_MAX_OPPORTUNITIES_PER_RUN
        )
    )

    # Source selection. These are owner choices, so they are named,
    # environment-backed settings rather than literals in the pipeline.
    facebook_ads_subreddits_raw: str = field(
        default_factory=lambda: _env_str(
            "FACEBOOK_ADS_SUBREDDITS",
            ",".join(DEFAULT_FACEBOOK_ADS_SUBREDDITS),
        )
    )
    reddit_posts_per_subreddit: int = field(
        default_factory=lambda: _env_int(
            "REDDIT_POSTS_PER_SUBREDDIT",
            DEFAULT_REDDIT_POSTS_PER_SUBREDDIT,
        )
    )
    google_trends_geo: str = field(
        default_factory=lambda: _env_str("GOOGLE_TRENDS_GEO", DEFAULT_COUNTRY_CODE)
    )
    google_trends_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "GOOGLE_TRENDS_SIGNAL_LIMIT",
            DEFAULT_GOOGLE_TRENDS_SIGNAL_LIMIT,
        )
    )
    hacker_news_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "HACKER_NEWS_SIGNAL_LIMIT",
            DEFAULT_HACKER_NEWS_SIGNAL_LIMIT,
        )
    )
    product_hunt_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "PRODUCT_HUNT_SIGNAL_LIMIT",
            DEFAULT_PRODUCT_HUNT_SIGNAL_LIMIT,
        )
    )
    github_trending_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "GITHUB_TRENDING_SIGNAL_LIMIT",
            DEFAULT_GITHUB_TRENDING_SIGNAL_LIMIT,
        )
    )
    meta_ad_library_country: str = field(
        default_factory=lambda: _env_str(
            "META_AD_LIBRARY_COUNTRY", DEFAULT_COUNTRY_CODE
        )
    )
    meta_ad_library_seed_keywords_raw: str = field(
        default_factory=lambda: _env_str(
            "META_AD_LIBRARY_SEED_KEYWORDS",
            ",".join(DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS),
        )
    )

    wikipedia_project: str = field(
        default_factory=lambda: _env_str(
            "WIKIPEDIA_PROJECT", DEFAULT_WIKIPEDIA_PROJECT
        )
    )
    wikipedia_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "WIKIPEDIA_SIGNAL_LIMIT", DEFAULT_WIKIPEDIA_SIGNAL_LIMIT
        )
    )
    wikipedia_seed_articles_raw: str = field(
        default_factory=lambda: _env_str(
            "WIKIPEDIA_SEED_ARTICLES",
            ",".join(DEFAULT_WIKIPEDIA_SEED_ARTICLES),
        )
    )
    youtube_api_key: Optional[str] = field(
        default_factory=lambda: _env_str("YOUTUBE_API_KEY")
    )
    youtube_region_code: str = field(
        default_factory=lambda: _env_str(
            "YOUTUBE_REGION_CODE", DEFAULT_COUNTRY_CODE
        )
    )
    youtube_signal_limit: int = field(
        default_factory=lambda: _env_int(
            "YOUTUBE_SIGNAL_LIMIT", DEFAULT_YOUTUBE_SIGNAL_LIMIT
        )
    )
    youtube_results_per_keyword: int = field(
        default_factory=lambda: _env_int(
            "YOUTUBE_RESULTS_PER_KEYWORD", DEFAULT_YOUTUBE_RESULTS_PER_KEYWORD
        )
    )
    youtube_lookback_days: int = field(
        default_factory=lambda: _env_int(
            "YOUTUBE_LOOKBACK_DAYS", DEFAULT_YOUTUBE_LOOKBACK_DAYS
        )
    )
    youtube_seed_keywords_raw: str = field(
        default_factory=lambda: _env_str(
            "YOUTUBE_SEED_KEYWORDS",
            ",".join(DEFAULT_YOUTUBE_SEED_KEYWORDS),
        )
    )

    @property
    def facebook_ads_subreddits(self) -> List[str]:
        return _parse_csv(self.facebook_ads_subreddits_raw)

    @property
    def meta_ad_library_seed_keywords(self) -> List[str]:
        return _parse_csv(self.meta_ad_library_seed_keywords_raw)

    @property
    def wikipedia_seed_articles(self) -> List[str]:
        return _parse_csv(self.wikipedia_seed_articles_raw)

    @property
    def youtube_seed_keywords(self) -> List[str]:
        return _parse_csv(self.youtube_seed_keywords_raw)

    # AI API keys and models
    gemini_api_key: Optional[str] = field(
        default_factory=lambda: _env_str("GEMINI_API_KEY")
    )
    gemini_model: str = field(
        default_factory=lambda: _env_str("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    )

    openrouter_api_key: Optional[str] = field(
        default_factory=lambda: _env_str("OPENROUTER_API_KEY")
    )
    openrouter_model: str = field(
        default_factory=lambda: _env_str(
            "OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL
        )
    )

    # Google Sheets. The sheet ID is deployment-specific personal
    # configuration: it comes only from the environment (the local
    # gitignored .env), never from a default in this
    # public repository. Without it, live runs fall back to mock
    # sheet logging.
    google_sheet_id: Optional[str] = field(
        default_factory=lambda: _env_str("GOOGLE_SHEET_ID")
    )
    google_sheet_worksheet: str = field(
        default_factory=lambda: _env_str(
            "GOOGLE_SHEET_WORKSHEET", DEFAULT_GOOGLE_SHEET_WORKSHEET
        )
    )
    google_sheet_facebook_worksheet: str = field(
        default_factory=lambda: _env_str(
            "GOOGLE_SHEET_FACEBOOK_WORKSHEET",
            DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
        )
    )
    google_sheet_tech_worksheet: str = field(
        default_factory=lambda: _env_str(
            "GOOGLE_SHEET_TECH_WORKSHEET",
            DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
        )
    )
    # Machine-owned tab holding signal-cache state when
    # SIGNAL_CACHE_BACKEND=sheets (see src/cache.py).
    google_sheet_signal_state_worksheet: str = field(
        default_factory=lambda: _env_str(
            "GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET",
            DEFAULT_GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET,
        )
    )
    google_service_account_file: Optional[str] = field(
        default_factory=lambda: _env_str(
            "GOOGLE_SERVICE_ACCOUNT_FILE",
            DEFAULT_GOOGLE_SERVICE_ACCOUNT_FILE,
        )
    )
    google_service_account_json: Optional[str] = field(
        default_factory=lambda: _env_str("GOOGLE_SERVICE_ACCOUNT_JSON")
    )

    # SMTP / alerts
    smtp_host: str = field(
        default_factory=lambda: _env_str("SMTP_HOST", DEFAULT_SMTP_HOST)
    )
    smtp_port: int = field(
        default_factory=lambda: _env_int("SMTP_PORT", DEFAULT_SMTP_PORT)
    )
    smtp_user: Optional[str] = field(default_factory=lambda: _env_str("SMTP_USER"))
    smtp_password: Optional[str] = field(
        default_factory=lambda: _env_str("SMTP_PASSWORD")
    )
    email_from: Optional[str] = field(
        default_factory=lambda: _env_str("EMAIL_FROM") or _env_str("SMTP_USER")
    )
    email_to: Optional[str] = field(default_factory=lambda: _env_str("EMAIL_TO"))

    # Telegram future stub
    telegram_bot_token: Optional[str] = field(
        default_factory=lambda: _env_str("TELEGRAM_BOT_TOKEN")
    )
    telegram_chat_id: Optional[str] = field(
        default_factory=lambda: _env_str("TELEGRAM_CHAT_ID")
    )

    # API-first scraper credentials. Meta's public links remain available
    # for manual research without a token, but they are not measured API
    # signals and are excluded from niche scoring.
    meta_access_token: Optional[str] = field(
        default_factory=lambda: _env_str("META_ACCESS_TOKEN")
        or _env_str("META_AD_LIBRARY_ACCESS_TOKEN")
    )
    meta_api_version: str = field(
        default_factory=lambda: _env_str(
            "META_API_VERSION", DEFAULT_META_API_VERSION
        )
    )
    serpapi_api_key: Optional[str] = field(
        default_factory=lambda: _env_str("SERPAPI_API_KEY")
    )
    serpapi_daily_limit: int = field(
        default_factory=lambda: _env_int(
            "SERPAPI_DAILY_LIMIT", DEFAULT_SERPAPI_DAILY_LIMIT
        )
    )

    # Signal-cache backend and bounds (structured metadata only; see
    # src/cache.py). The file backend is the default for local runs and
    # forks; the local production runner selects the sheets
    # backend so production state persists in the owner's Google
    # Sheet and the local cache file stays disposable.
    signal_cache_backend: str = field(
        default_factory=lambda: _env_str(
            "SIGNAL_CACHE_BACKEND", DEFAULT_SIGNAL_CACHE_BACKEND
        )
    )
    signal_cache_retention_days: int = field(
        default_factory=lambda: _env_int(
            "SIGNAL_CACHE_RETENTION_DAYS",
            DEFAULT_SIGNAL_CACHE_RETENTION_DAYS,
        )
    )
    signal_cache_max_entries: int = field(
        default_factory=lambda: _env_int(
            "SIGNAL_CACHE_MAX_ENTRIES", DEFAULT_SIGNAL_CACHE_MAX_ENTRIES
        )
    )

    # Directories
    base_dir: Path = BASE_DIR
    output_dir: Path = OUTPUT_DIR
    data_dir: Path = DATA_DIR

    def ensure_directories(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)


# Singleton instance
settings = Settings()
settings.ensure_directories()
