"""Shared named values for Opportunity-Radar.

Owner/deployment choices still belong in ``config.settings`` as
environment-backed settings. This module holds the fixed defaults and
domain labels that more than one module needs, so each meaningful value
has one source of truth instead of repeated literals.
"""

# Track keys are the stable identifiers used in configuration and the CLI.
TRACK_FACEBOOK_ADS = "facebook_ads"
TRACK_AI_TECH = "ai_tech"
ALL_TRACKS = (TRACK_FACEBOOK_ADS, TRACK_AI_TECH)
TRACK_CHOICE_ALL = "all"

# Track labels are the human-readable values stored on signals/opportunities
# and used for worksheet routing.
TRACK_LABEL_FACEBOOK_ADS = "Facebook Ads"
TRACK_LABEL_AI_TECH = "AI/Tech"
TRACK_LABELS_BY_KEY = {
    TRACK_FACEBOOK_ADS: TRACK_LABEL_FACEBOOK_ADS,
    TRACK_AI_TECH: TRACK_LABEL_AI_TECH,
}

# Opportunity and signal state labels.
ALERT_SENT_YES = "Yes"
ALERT_SENT_NO = "No"
OPPORTUNITY_STATUS_NEW = "New"
SOURCE_ROLE_DISCOVERY = "discovery"
SOURCE_ROLE_DEMAND_SIGNAL = "demand_signal"
SOURCE_ROLE_SATURATION_CHECK = "saturation_check"
SOURCE_ROLE_PAIN_DISCOVERY = "pain_discovery"

# RawSignal metadata key used to prevent public-link-only Meta records from
# being scored as measured advertising data.
META_API_MEASURED_METADATA_KEY = "api_measured"

# Google Sheets worksheet defaults. Do not rename the live tabs casually:
# existing data and routing depend on these names.
DEFAULT_GOOGLE_SHEET_WORKSHEET = "FacebookAd"
DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET = "FacebookAd"
DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET = "Tech"
# Machine-owned tab for signal-cache state when the sheets backend is
# selected; it must differ from the opportunity tabs above.
DEFAULT_GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET = "SignalState"

# Model and service defaults. Environment variables in config.settings can
# override these without code changes.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587
DEFAULT_META_API_VERSION = "v27.0"
DEFAULT_REDDIT_USER_AGENT = "OpportunityRadar/1.0"
DEFAULT_COUNTRY_CODE = "US"

# Pipeline defaults.
DEFAULT_MIN_NET_SCORE_ALERT = 5.0
DEFAULT_MAX_OPPORTUNITIES_PER_RUN = 15
DEFAULT_SERPAPI_DAILY_LIMIT = 5
# Signal-cache state stays small and structured: only identity/momentum
# metadata is stored (never raw titles, bodies, or URLs), entries not
# seen within the retention window are pruned, and a hard entry cap
# bounds the file size no matter how many signals are collected.
DEFAULT_SIGNAL_CACHE_RETENTION_DAYS = 90
DEFAULT_SIGNAL_CACHE_MAX_ENTRIES = 5000
# Signal-cache storage backend: a local gitignored JSON file by default
# (local runs and forks), or a machine-owned worksheet in the configured
# Google Sheet for ephemeral deployments where no local file persists.
SIGNAL_CACHE_BACKEND_FILE = "file"
SIGNAL_CACHE_BACKEND_SHEETS = "sheets"
DEFAULT_SIGNAL_CACHE_BACKEND = SIGNAL_CACHE_BACKEND_FILE

# Source-selection defaults used by the radar pipeline. Each can be
# overridden through config.settings environment variables.
DEFAULT_FACEBOOK_ADS_SUBREDDITS = (
    "FacebookAds",
    "ecommerce",
    "dropship",
    "PPC",
)
DEFAULT_REDDIT_POSTS_PER_SUBREDDIT = 8
DEFAULT_GOOGLE_TRENDS_SIGNAL_LIMIT = 10
DEFAULT_HACKER_NEWS_SIGNAL_LIMIT = 10
DEFAULT_PRODUCT_HUNT_SIGNAL_LIMIT = 8
DEFAULT_GITHUB_TRENDING_SIGNAL_LIMIT = 8
DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS = (
    "pain relief patch",
    "posture corrector",
    "mushroom coffee alternative",
    "portable air purifier",
    "smart pet feeder",
    "red light therapy mask",
    "sleep mouth tape",
    "heatless hair curler",
    "magnesium glycinate supplement",
    "ergonomic seat cushion",
)

# Wikipedia pageviews source (Facebook Ads track): public, keyless API.
# Seed articles are canonical English Wikipedia titles for consumer niches;
# a missing title is skipped by the scraper, so the owner can tune the list.
DEFAULT_WIKIPEDIA_PROJECT = "en.wikipedia"
DEFAULT_WIKIPEDIA_SIGNAL_LIMIT = 8
DEFAULT_WIKIPEDIA_SEED_ARTICLES = (
    "Air_purifier",
    "Light_therapy",
    "Weighted_blanket",
    "Standing_desk",
    "Kombucha",
    "Sleep_hygiene",
    "Probiotic",
    "Back_pain",
)

# YouTube Data API source (Facebook Ads track): needs the owner's own free
# API key. Seed keywords default to the same product phrases used for the
# Meta Ad Library check so both sources look at the same niches.
DEFAULT_YOUTUBE_SEED_KEYWORDS = DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS
DEFAULT_YOUTUBE_SIGNAL_LIMIT = 10
DEFAULT_YOUTUBE_RESULTS_PER_KEYWORD = 2
DEFAULT_YOUTUBE_LOOKBACK_DAYS = 14

# Local file and directory names.
OUTPUT_DIR_NAME = "output"
DATA_DIR_NAME = "data"
CACHE_DIR_NAME = "cache"
MOCK_SIGNALS_FILENAME = "mock_signals.json"
SIGNAL_STATE_FILENAME = "signal_state.json"
SERPAPI_USAGE_FILENAME = "serpapi_usage.json"
EMAIL_PREVIEW_FILENAME = "latest_email_preview.html"
SHEET_PREVIEW_FILENAME = "latest_sheet_preview.csv"
SHEET_PREVIEW_FILENAME_TEMPLATE = "latest_sheet_preview_{worksheet}.csv"
MOCK_SHEET_ROWS_FILENAME_TEMPLATE = "mock_sheet_rows_{timestamp}.{extension}"

# Shared formatting values.
ISO_DATE_FORMAT = "%Y-%m-%d"
UTC_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S UTC"
FILE_TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"
JSON_INDENT_SPACES = 2
TEXT_ENCODING = "utf-8"

# HTTP client identity values.
APP_USER_AGENT = "OpportunityRadar/1.0"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36 OpportunityRadar/1.0"
)
GOOGLE_TRENDS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OpportunityRadar/1.0"
)
