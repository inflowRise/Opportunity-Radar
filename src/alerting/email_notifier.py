"""Build and optionally send the daily opportunity digest.

Email configuration is optional: when it is absent or the run is dry, the
notifier produces a local preview rather than treating email as a required
pipeline dependency.
"""

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from typing import List, Optional
from pathlib import Path
from src.alerting.base import BaseNotifier, logger
from src.models import Opportunity
from config.constants import (
    EMAIL_PREVIEW_FILENAME,
    ISO_DATE_FORMAT,
    TEXT_ENCODING,
    TRACK_LABEL_FACEBOOK_ADS,
)
from config.settings import settings


SMTP_SSL_PORT = 465
SMTP_TIMEOUT_SECONDS = 20
PLAIN_TEXT_SEPARATOR_WIDTH = 50
HIGH_NET_SCORE_THRESHOLD = 7.0
HIGH_SCORE_COLOR = "#10b981"
DEFAULT_SCORE_COLOR = "#3b82f6"
FACEBOOK_TRACK_BADGE_BACKGROUND = "#f3f4f6"
FACEBOOK_TRACK_BADGE_COLOR = "#1f2937"
TECH_TRACK_BADGE_BACKGROUND = "#eff6ff"
TECH_TRACK_BADGE_COLOR = "#1d4ed8"


class EmailNotifier(BaseNotifier):
    def __init__(
        self,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_user: Optional[str] = None,
        smtp_password: Optional[str] = None,
        email_from: Optional[str] = None,
        email_to: Optional[str] = None,
        dry_run: bool = False
    ):
        super().__init__(name="SMTP-Email-Notifier")
        self.smtp_host = smtp_host or settings.smtp_host
        self.smtp_port = smtp_port or settings.smtp_port
        self.smtp_user = smtp_user or settings.smtp_user
        self.smtp_password = smtp_password or settings.smtp_password
        self.email_from = email_from or settings.email_from
        self.email_to = email_to or settings.email_to
        self.dry_run = dry_run

    def send_digest(self, opportunities: List[Opportunity]) -> bool:
        if not opportunities:
            logger.info("No opportunities to send in email digest.")
            return False

        today_str = datetime.utcnow().strftime(ISO_DATE_FORMAT)
        subject = f"🎯 Radar Digest: {len(opportunities)} New Opportunities Found ({today_str})"

        html_body = self._build_html_template(opportunities, today_str)
        text_body = self._build_plain_text_template(opportunities, today_str)

        # In dry run mode, always save HTML preview locally
        preview_path = settings.output_dir / EMAIL_PREVIEW_FILENAME
        settings.output_dir.mkdir(parents=True, exist_ok=True)
        with open(preview_path, "w", encoding=TEXT_ENCODING) as f:
            f.write(html_body)
        logger.info(f"[EmailPreview] Generated local email HTML preview at: {preview_path}")

        if self.dry_run:
            logger.info("[DRY-RUN] Skipping actual SMTP transmission. Preview saved.")
            return True

        if not (self.smtp_host and self.smtp_user and self.smtp_password and self.email_to):
            logger.warning("SMTP credentials incomplete in settings. Skipping email dispatch.")
            return False

        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = self.email_from or self.smtp_user
            msg["To"] = self.email_to

            msg.attach(MIMEText(text_body, "plain"))
            msg.attach(MIMEText(html_body, "html"))

            logger.info(f"Connecting to SMTP server {self.smtp_host}:{self.smtp_port}...")
            if self.smtp_port == SMTP_SSL_PORT:
                server = smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
            else:
                server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
                server.starttls()

            server.login(self.smtp_user, self.smtp_password)
            server.sendmail(msg["From"], [self.email_to], msg.as_string())
            server.quit()
            logger.info(f"Successfully sent daily opportunity email digest to {self.email_to}!")
            return True

        except Exception as e:
            logger.error(f"Failed to send email digest via SMTP: {e}", exc_info=True)
            return False

    def _build_plain_text_template(self, opportunities: List[Opportunity], today_str: str) -> str:
        lines = [
            f"=== FACEBOOK ADS & AI/TECH OPPORTUNITY RADAR ===",
            f"Run Date: {today_str}",
            f"Total Opportunities: {len(opportunities)}",
            "=" * PLAIN_TEXT_SEPARATOR_WIDTH,
            ""
        ]

        for idx, opp in enumerate(opportunities, start=1):
            lines.extend([
                f"[{idx}] {opp.title} ({opp.track})",
                f"    Vertical:    {opp.target_vertical}",
                f"    Net Score:   {opp.net_opportunity_score}/10 (Demand: {opp.demand_score}, Saturation: {opp.saturation_score})",
                f"    Market Gap:  {opp.why_unsaturated}",
                f"    Execution:   {opp.actionable_angle}",
                f"    Source:      {opp.source_url}",
                "-" * PLAIN_TEXT_SEPARATOR_WIDTH
            ])

        lines.append("\nView full live database on Google Sheets.")
        return "\n".join(lines)

    def _build_html_template(self, opportunities: List[Opportunity], today_str: str) -> str:
        # Sort opportunities by net opportunity score descending
        sorted_opps = sorted(opportunities, key=lambda o: o.net_opportunity_score, reverse=True)
        top_score = sorted_opps[0].net_opportunity_score if sorted_opps else 0.0

        cards_html = []
        for opp in sorted_opps:
            score_color = (
                HIGH_SCORE_COLOR
                if opp.net_opportunity_score >= HIGH_NET_SCORE_THRESHOLD
                else DEFAULT_SCORE_COLOR
            )
            track_badge_bg = (
                FACEBOOK_TRACK_BADGE_BACKGROUND
                if opp.track == TRACK_LABEL_FACEBOOK_ADS
                else TECH_TRACK_BADGE_BACKGROUND
            )
            track_badge_color = (
                FACEBOOK_TRACK_BADGE_COLOR
                if opp.track == TRACK_LABEL_FACEBOOK_ADS
                else TECH_TRACK_BADGE_COLOR
            )

            card = f"""
            <div style="background: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
                    <div>
                        <span style="display: inline-block; background: {track_badge_bg}; color: {track_badge_color}; font-size: 11px; font-weight: 700; text-transform: uppercase; padding: 3px 8px; border-radius: 4px; margin-right: 8px;">
                            {opp.track}
                        </span>
                        <span style="font-size: 12px; color: #6b7280; font-weight: 500;">
                            {opp.target_vertical}
                        </span>
                        <h2 style="font-size: 18px; color: #111827; margin: 6px 0 0 0; line-height: 1.3;">
                            {opp.title}
                        </h2>
                    </div>
                    <div style="text-align: right; min-width: 80px;">
                        <span style="display: inline-block; background: {score_color}; color: #ffffff; font-size: 14px; font-weight: 800; padding: 6px 12px; border-radius: 20px;">
                            ★ {opp.net_opportunity_score}
                        </span>
                        <div style="font-size: 10px; color: #6b7280; margin-top: 4px;">Net Score</div>
                    </div>
                </div>

                <div style="display: flex; gap: 16px; background: #f9fafb; padding: 10px 14px; border-radius: 6px; margin-bottom: 14px; font-size: 12px; color: #374151;">
                    <div><strong>Demand Score:</strong> {opp.demand_score}/10</div>
                    <div><strong>Saturation Score:</strong> {opp.saturation_score}/10</div>
                    <div><strong>Status:</strong> {opp.status}</div>
                </div>

                <div style="margin-bottom: 12px;">
                    <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: #4b5563; margin-bottom: 4px;">
                        💡 Why It's Unsaturated (Market Gap)
                    </div>
                    <div style="font-size: 13px; color: #1f2937; line-height: 1.5;">
                        {opp.why_unsaturated}
                    </div>
                </div>

                <div style="margin-bottom: 14px;">
                    <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: #1e40af; margin-bottom: 4px;">
                        🚀 Actionable Angle / Ad Execution
                    </div>
                    <div style="font-size: 13px; color: #111827; line-height: 1.5; background: #eff6ff; border-left: 3px solid #2563eb; padding: 8px 12px; border-radius: 0 4px 4px 0;">
                        {opp.actionable_angle}
                    </div>
                </div>

                <div style="margin-top: 14px; border-top: 1px solid #f3f4f6; padding-top: 10px;">
                    <a href="{opp.source_url}" target="_blank" style="color: #2563eb; font-size: 12px; text-decoration: none; font-weight: 600;">
                        🔗 Inspect Signal / Ad Library Source &rarr;
                    </a>
                </div>
            </div>
            """
            cards_html.append(card)

        all_cards = "\n".join(cards_html)

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Opportunity Radar Digest</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f3f4f6; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
    <div style="max-width: 680px; margin: 0 auto; padding: 24px 16px;">
        <!-- Header -->
        <div style="background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%); color: #ffffff; border-radius: 12px; padding: 28px 24px; margin-bottom: 24px;">
            <div style="font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 1px; color: #93c5fd; margin-bottom: 6px;">
                Opportunity Radar Intelligence
            </div>
            <h1 style="font-size: 24px; margin: 0 0 10px 0; font-weight: 800;">
                Daily Radar Digest
            </h1>
            <p style="margin: 0; font-size: 14px; color: #cbd5e1;">
                Discovered <strong>{len(opportunities)} high-potential opportunities</strong> on {today_str}. Peak Net Score: <strong>★ {top_score}</strong>.
            </p>
        </div>

        <!-- Cards -->
        {all_cards}

        <!-- Footer -->
        <div style="text-align: center; padding: 20px 0; font-size: 12px; color: #9ca3af;">
            <p style="margin: 0 0 6px 0;">All opportunities automatically synchronized with Google Sheets.</p>
            <p style="margin: 0;">Automated by Opportunity Radar &bull; Zero-Cost Architecture</p>
        </div>
    </div>
</body>
</html>
"""
        return html
