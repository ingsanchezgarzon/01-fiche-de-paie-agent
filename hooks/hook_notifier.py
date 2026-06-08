"""Hook: Post-execution notifications.

Fires after the pipeline completes successfully. Ships with a console
notifier (always on) and a Teams webhook notifier (opt-in via env var).

Usage:
    from hooks.hook_notifier import notify

    notify(stats, output_path)

Environment variables:
    TEAMS_WEBHOOK_URL   Microsoft Teams incoming webhook URL.
                        Leave unset to disable Teams notifications.
    SLACK_WEBHOOK_URL   Slack incoming webhook URL.
                        Leave unset to disable Slack notifications.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class PipelineStats:
    """Container for pipeline run statistics passed to notifiers."""

    def __init__(
        self,
        pdfs_processed: int,
        payslips_parsed: int,
        excluded: int,
        duplicates_resolved: int,
        final_rows: int,
        output_path: Path,
        errors: list[str] | None = None,
    ) -> None:
        self.pdfs_processed = pdfs_processed
        self.payslips_parsed = payslips_parsed
        self.excluded = excluded
        self.duplicates_resolved = duplicates_resolved
        self.final_rows = final_rows
        self.output_path = output_path
        self.errors = errors or []
        self.timestamp = datetime.now().isoformat(timespec="seconds")


def notify(stats: PipelineStats) -> None:
    """Fire all configured notifiers."""
    _notify_console(stats)
    _notify_teams(stats)
    _notify_slack(stats)


# ---------------------------------------------------------------------------
# Console notifier (always active)
# ---------------------------------------------------------------------------

def _notify_console(stats: PipelineStats) -> None:
    lines = [
        "",
        "=" * 48,
        "  PAYSLIP PIPELINE — RUN COMPLETE",
        "=" * 48,
        f"  Timestamp   : {stats.timestamp}",
        f"  PDFs processed    : {stats.pdfs_processed}",
        f"  Payslips parsed   : {stats.payslips_parsed}",
        f"  Excluded (non-payslip): {stats.excluded}",
        f"  Duplicates resolved   : {stats.duplicates_resolved}",
        f"  Final rows in Excel   : {stats.final_rows}",
        f"  Output file   : {stats.output_path}",
    ]
    if stats.errors:
        lines.append(f"  Errors        : {len(stats.errors)}")
        for e in stats.errors[:5]:
            lines.append(f"    • {e}")
    lines.append("=" * 48)
    print("\n".join(lines))


# ---------------------------------------------------------------------------
# Teams notifier (opt-in via TEAMS_WEBHOOK_URL env var)
# ---------------------------------------------------------------------------

def _notify_teams(stats: PipelineStats) -> None:
    url = os.getenv("TEAMS_WEBHOOK_URL")
    if not url:
        return
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": "0076D7",
        "summary": "Payslip Pipeline completed",
        "sections": [
            {
                "activityTitle": "Payslip ETL Pipeline — Run complete",
                "activitySubtitle": stats.timestamp,
                "facts": [
                    {"name": "PDFs processed", "value": str(stats.pdfs_processed)},
                    {"name": "Payslips extracted", "value": str(stats.payslips_parsed)},
                    {"name": "Final rows", "value": str(stats.final_rows)},
                    {"name": "Errors", "value": str(len(stats.errors)) if stats.errors else "none"},
                ],
            }
        ],
    }
    _post(url, payload, "Teams")


# ---------------------------------------------------------------------------
# Slack notifier (opt-in via SLACK_WEBHOOK_URL env var)
# ---------------------------------------------------------------------------

def _notify_slack(stats: PipelineStats) -> None:
    url = os.getenv("SLACK_WEBHOOK_URL")
    if not url:
        return
    status = ":white_check_mark:" if not stats.errors else ":warning:"
    payload = {
        "text": (
            f"{status} *Payslip Pipeline* completed — "
            f"{stats.final_rows} rows → `{stats.output_path.name}`"
        )
    }
    _post(url, payload, "Slack")


def _post(url: str, payload: dict, name: str) -> None:
    try:
        import urllib.request

        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=10)
        logger.info("%s notification sent.", name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to send %s notification: %s", name, exc)
