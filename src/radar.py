"""Coordinate one complete Opportunity Radar run.

This module is the boundary between signal collection, evidence annotation,
scoring, optional persistence, alerts, and sheet logging.  The dry-run and
mock-mode branches are intentionally kept here so callers can exercise the
same pipeline without changing scraper or scorer implementations.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.models import RawSignal, Opportunity, RadarReport
from src.evidence import (
    VALIDATION_EVIDENCE_TYPES,
    VALIDATION_STATUS_COMPLETE,
    VALIDATION_STATUS_DISCOVERY_ONLY,
    VALIDATION_STATUS_PARTIAL,
    annotate_signals,
    build_evidence_clusters,
)
from src.cache import build_signal_state_cache
from src.scrapers import (
    RedditScraper,
    GoogleTrendsScraper,
    MetaAdLibraryChecker,
    HackerNewsScraper,
    ProductHuntScraper,
    GitHubTrendingScraper,
    WikipediaPageviewsScraper,
    YouTubeTrendScraper,
)
from src.scoring import OpportunityScoringEngine
from src.sheets import GoogleSheetsClient, MockSheetsLogger
from src.alerting import EmailNotifier, TelegramNotifier
from config.constants import (
    ALERT_SENT_YES,
    META_API_MEASURED_METADATA_KEY,
    MOCK_SIGNALS_FILENAME,
    TEXT_ENCODING,
    TRACK_AI_TECH,
    TRACK_FACEBOOK_ADS,
    TRACK_LABEL_AI_TECH,
    TRACK_LABEL_FACEBOOK_ADS,
    UTC_DATETIME_FORMAT,
)
from config.settings import settings

PIPELINE_LOGGER_NAME = "OpportunityRadar.Pipeline"
EVIDENCE_CLUSTER_LOG_LIMIT = 5
logger = logging.getLogger(PIPELINE_LOGGER_NAME)


class OpportunityRadar:
    def __init__(
        self,
        dry_run: bool = True,
        mock_mode: bool = False,
        tracks: Optional[List[str]] = None
    ):
        self.dry_run = dry_run
        self.mock_mode = mock_mode
        self.tracks = tracks or settings.tracks
        self.scoring_engine = OpportunityScoringEngine(force_mock=self.mock_mode)
        self._sheets_client: Optional[GoogleSheetsClient] = None

    def _has_live_sheet_config(self) -> bool:
        """True when a sheet ID and service-account credentials exist."""
        has_credentials = bool(settings.google_service_account_json) or (
            settings.google_service_account_file
            and (settings.base_dir / settings.google_service_account_file).exists()
        )
        return bool(settings.google_sheet_id) and has_credentials

    def _get_sheets_client(self) -> GoogleSheetsClient:
        """Shared live Sheets client for signal state and opportunity rows."""
        if self._sheets_client is None:
            self._sheets_client = GoogleSheetsClient(
                sheet_id=settings.google_sheet_id,
                worksheet_name=settings.google_sheet_worksheet,
                service_account_file=settings.google_service_account_file,
                service_account_json=settings.google_service_account_json,
                track_worksheets={
                    TRACK_LABEL_FACEBOOK_ADS: settings.google_sheet_facebook_worksheet,
                    TRACK_FACEBOOK_ADS: settings.google_sheet_facebook_worksheet,
                    TRACK_LABEL_AI_TECH: settings.google_sheet_tech_worksheet,
                    TRACK_AI_TECH: settings.google_sheet_tech_worksheet,
                },
            )
        return self._sheets_client

    def collect_signals(self) -> List[RawSignal]:
        """Collects raw signals from configured sources or mock dataset."""
        if self.mock_mode:
            logger.info("Collecting signals from local mock dataset...")
            mock_file = settings.data_dir / MOCK_SIGNALS_FILENAME
            if mock_file.exists():
                with open(mock_file, "r", encoding=TEXT_ENCODING) as f:
                    data = json.load(f)
                signals = [RawSignal(**item) for item in data]
                signals = annotate_signals(signals)
                logger.info(f"Loaded {len(signals)} signals from {mock_file.name}")
                return signals
            else:
                logger.warning(f"Mock file not found at {mock_file}. Falling back to live scrapers.")

        signals: List[RawSignal] = []

        # Track 1: Facebook Ads Focus
        if TRACK_FACEBOOK_ADS in self.tracks:
            logger.info("--- [Track: Facebook Ads] Running scrapers ---")
            reddit_fb = RedditScraper(
                subreddits=settings.facebook_ads_subreddits,
                track=TRACK_LABEL_FACEBOOK_ADS,
                limit_per_sub=settings.reddit_posts_per_subreddit
            )
            gtrends = GoogleTrendsScraper(
                geo=settings.google_trends_geo,
                track=TRACK_LABEL_FACEBOOK_ADS,
                limit=settings.google_trends_signal_limit,
            )
            meta_adlib = MetaAdLibraryChecker(
                seed_keywords=settings.meta_ad_library_seed_keywords,
                track=TRACK_LABEL_FACEBOOK_ADS,
                country=settings.meta_ad_library_country,
            )

            wikipedia = WikipediaPageviewsScraper(
                seed_articles=settings.wikipedia_seed_articles,
                project=settings.wikipedia_project,
                limit=settings.wikipedia_signal_limit,
                track=TRACK_LABEL_FACEBOOK_ADS,
            )
            youtube = YouTubeTrendScraper(
                api_key=settings.youtube_api_key,
                seed_keywords=settings.youtube_seed_keywords,
                limit=settings.youtube_signal_limit,
                results_per_keyword=settings.youtube_results_per_keyword,
                lookback_days=settings.youtube_lookback_days,
                region_code=settings.youtube_region_code,
                track=TRACK_LABEL_FACEBOOK_ADS,
            )

            signals.extend(reddit_fb.run())
            signals.extend(gtrends.run())
            signals.extend(meta_adlib.run())
            signals.extend(wikipedia.run())
            signals.extend(youtube.run())

        # Track 2: AI / Tech Advancements Focus
        if TRACK_AI_TECH in self.tracks:
            logger.info("--- [Track: AI/Tech] Running scrapers ---")
            hn = HackerNewsScraper(
                limit=settings.hacker_news_signal_limit,
                track=TRACK_LABEL_AI_TECH,
            )
            ph = ProductHuntScraper(
                limit=settings.product_hunt_signal_limit,
                track=TRACK_LABEL_AI_TECH,
            )
            gh = GitHubTrendingScraper(
                limit=settings.github_trending_signal_limit,
                track=TRACK_LABEL_AI_TECH,
            )

            signals.extend(hn.run())
            signals.extend(ph.run())
            signals.extend(gh.run())

        signals = annotate_signals(signals)

        if not self.mock_mode:
            # Dry-runs read stored state (for realistic momentum) but
            # never write it back, whichever backend is configured.
            sheets_client = (
                self._get_sheets_client()
                if self._has_live_sheet_config()
                else None
            )
            cache = build_signal_state_cache(sheets_client=sheets_client)
            signals = cache.update_and_deduplicate(
                signals, persist=not self.dry_run
            )

        logger.info(f"Total raw signals gathered: {len(signals)}")
        return signals

    def log_evidence_summary(
        self, signals: List[RawSignal]
    ) -> Tuple[Dict[str, int], List[str], List[str]]:
        """Return and log aggregate evidence diagnostics without affecting the run."""
        clusters = build_evidence_clusters(signals)
        corroborated_clusters = [
            cluster for cluster in clusters.values() if cluster.corroborated
        ]
        independently_corroborated_clusters = [
            cluster for cluster in clusters.values() if cluster.independently_corroborated
        ]
        validation_clusters = [
            cluster for cluster in clusters.values() if cluster.has_validation_evidence
        ]
        complete_validation_clusters = [
            cluster
            for cluster in clusters.values()
            if cluster.has_complete_validation_evidence
        ]
        validation_status_counts = {
            status: sum(
                cluster.validation_status == status for cluster in clusters.values()
            )
            for status in (
                VALIDATION_STATUS_COMPLETE,
                VALIDATION_STATUS_PARTIAL,
                VALIDATION_STATUS_DISCOVERY_ONLY,
            )
        }
        discovery_only_clusters = [
            cluster for cluster in clusters.values() if cluster.discovery_only
        ]
        negative_evidence_clusters = [
            cluster for cluster in clusters.values() if cluster.has_negative_evidence
        ]
        persistent_clusters = [
            cluster for cluster in clusters.values() if cluster.observation_span_days > 0
        ]
        summary = {
            "validated_signal_count": sum(
                1
                for signal in signals
                if signal.metadata.get("evidence_type")
                in VALIDATION_EVIDENCE_TYPES
            ),
            "cluster_count": len(clusters),
            "corroborated_cluster_count": len(corroborated_clusters),
            "independently_corroborated_cluster_count": len(
                independently_corroborated_clusters
            ),
            "validation_cluster_count": len(validation_clusters),
            "complete_validation_cluster_count": len(complete_validation_clusters),
            "complete_validation_status_count": validation_status_counts[
                VALIDATION_STATUS_COMPLETE
            ],
            "partial_validation_status_count": validation_status_counts[
                VALIDATION_STATUS_PARTIAL
            ],
            "discovery_only_status_count": validation_status_counts[
                VALIDATION_STATUS_DISCOVERY_ONLY
            ],
            "discovery_only_cluster_count": len(discovery_only_clusters),
            "negative_evidence_cluster_count": len(negative_evidence_clusters),
            "persistent_cluster_count": len(persistent_clusters),
            "duplicate_url_count": sum(
                cluster.duplicate_url_count for cluster in clusters.values()
            ),
            "normalized_duplicate_url_count": sum(
                cluster.normalized_duplicate_url_count
                for cluster in clusters.values()
            ),
        }
        corroborated_topics = sorted(cluster.topic for cluster in corroborated_clusters)
        complete_validation_topics = sorted(
            cluster.topic for cluster in complete_validation_clusters
        )
        corroborated_topic_source_counts = {
            cluster.topic: cluster.independent_source_count
            for cluster in sorted(corroborated_clusters, key=lambda item: item.topic)
        }
        top_clusters = sorted(
            clusters.values(),
            key=lambda cluster: (
                cluster.independent_source_count,
                len(cluster.signals),
                cluster.topic,
            ),
            reverse=True,
        )[:EVIDENCE_CLUSTER_LOG_LIMIT]
        top_cluster_summary = ", ".join(
            f"{cluster.topic} ({cluster.independent_source_count} sources, "
            f"{len(cluster.signals)} signals, "
            f"max seen {cluster.maximum_seen_count}, "
            f"momentum {','.join(sorted(cluster.momentum_labels)) or 'unavailable'})"
            for cluster in top_clusters
        ) or "none"
        logger.info(
            "Evidence summary: %d validated signals; clusters: %d total, %d corroborated, %d with validation evidence, %d complete validation, %d partial validation, %d discovery-only, %d with negative evidence; top: %s",
            summary["validated_signal_count"],
            summary["cluster_count"],
            summary["corroborated_cluster_count"],
            summary["validation_cluster_count"],
            summary["complete_validation_cluster_count"],
            summary["partial_validation_status_count"],
            summary["discovery_only_cluster_count"],
            summary["negative_evidence_cluster_count"],
            top_cluster_summary,
        )
        return (
            summary,
            corroborated_topics,
            complete_validation_topics,
            corroborated_topic_source_counts,
        )

    def score_opportunities(self, signals: List[RawSignal]) -> List[Opportunity]:
        """Synthesizes raw signals into high-potential scored opportunities."""
        if not signals:
            return []

        measured_signals = [
            signal
            for signal in signals
            if signal.metadata.get(META_API_MEASURED_METADATA_KEY, True)
        ]
        if not measured_signals:
            # Public/manual-only records are useful research links, but must
            # not become scored opportunities without measured evidence.
            logger.info("No measured API signals available for scoring.")
            return []

        opportunities = self.scoring_engine.score_signals(measured_signals)

        # Sort descending by Net Opportunity Score
        opportunities.sort(key=lambda o: o.net_opportunity_score, reverse=True)

        # Cap at maximum configured limit
        capped = opportunities[: settings.max_opportunities_per_run]
        logger.info(f"Top {len(capped)} opportunities retained after scoring.")
        return capped

    def log_to_sheets(self, opportunities: List[Opportunity]) -> int:
        """Appends rows to Google Sheet (or mock sheet in dry-run mode)."""
        if not opportunities:
            return 0

        has_sheet_id = bool(settings.google_sheet_id)
        has_live_sheet_config = self._has_live_sheet_config()

        if self.dry_run or not has_live_sheet_config:
            # Missing live credentials must remain safe: development and
            # misconfigured local runs preview rows instead of failing into a
            # partial or accidental external write.
            if not self.dry_run and not has_sheet_id:
                logger.warning("GOOGLE_SHEET_ID is not configured. Forcing mock sheet logging.")
            elif not has_live_sheet_config and not self.dry_run:
                logger.warning("No Google Service Account credentials found. Forcing mock sheet logging.")
            logger.info("Executing Google Sheets logging in DRY-RUN / MOCK mode...")
            mock_logger = MockSheetsLogger()
            return mock_logger.append_opportunities(opportunities)
        else:
            logger.info("Connecting to live Google Sheet...")
            return self._get_sheets_client().append_opportunities(opportunities)

    def dispatch_alerts(self, opportunities: List[Opportunity], force_send: bool = False) -> bool:
        """Dispatches email digest alert (and updates opp.alert_sent flag)."""
        if not opportunities:
            return False

        # Filter opportunities above alert threshold
        qualified = [
            opp for opp in opportunities
            if opp.net_opportunity_score >= settings.min_net_score_alert
        ]

        if not qualified:
            logger.info(f"No opportunities met the minimum alert threshold (>= {settings.min_net_score_alert}).")
            return False

        email_notifier = EmailNotifier(dry_run=self.dry_run and not force_send)
        success = email_notifier.send_digest(qualified)

        if success and not self.dry_run:
            for opp in qualified:
                opp.alert_sent = ALERT_SENT_YES

        # Optional Telegram alert stub trigger
        if settings.telegram_bot_token and settings.telegram_chat_id:
            TelegramNotifier().send_digest(qualified)

        return success

    def run(self, force_send_alert: bool = False) -> RadarReport:
        """Full end-to-end execution of Opportunity Radar."""
        run_date = datetime.utcnow().strftime(UTC_DATETIME_FORMAT)
        logger.info(f"============================================================")
        logger.info(f"  STARTING OPPORTUNITY RADAR RUN - {run_date}")
        logger.info(f"  Mode: {'DRY-RUN' if self.dry_run else 'LIVE'} | Mock: {self.mock_mode}")
        logger.info(f"  Tracks: {', '.join(self.tracks)}")
        logger.info(f"============================================================")

        # 1. Scrape Signals
        signals = self.collect_signals()
        (
            evidence_summary,
            corroborated_topics,
            complete_validation_topics,
            corroborated_topic_source_counts,
        ) = self.log_evidence_summary(signals)

        # 2. Score with AI Fallback Engine
        opportunities = self.score_opportunities(signals)

        # 3. Dispatch Email Alert Digest (so Alert Sent column accurately reflects status)
        alerts_sent = self.dispatch_alerts(opportunities, force_send=force_send_alert)

        # 4. Log to Google Sheet (11 Columns per track sheet)
        rows_logged = self.log_to_sheets(opportunities)

        report = RadarReport(
            run_date=run_date,
            signals_scanned=len(signals),
            opportunities_found=len(opportunities),
            opportunities=opportunities,
            alerts_dispatched=1 if alerts_sent else 0,
            evidence_summary=evidence_summary,
            corroborated_topics=corroborated_topics,
            complete_validation_topics=complete_validation_topics,
            corroborated_topic_source_counts=corroborated_topic_source_counts,
        )

        logger.info(f"============================================================")
        logger.info(f"  RADAR RUN COMPLETED")
        logger.info(f"  Signals Scanned:       {report.signals_scanned}")
        logger.info(f"  Opportunities Scored:  {report.opportunities_found}")
        logger.info(f"  Rows Logged to Sheet:  {rows_logged}")
        logger.info(f"  Alert Digest Status:   {'Dispatched/Previewed' if alerts_sent else 'Skipped'}")
        logger.info(f"============================================================")

        return report
