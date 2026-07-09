"""Run the retention purge (cron-friendly).

    python -m scripts.run_retention            # purge + audit row
    python -m scripts.run_retention --dry-run  # report only, no changes

Cutoff = now - RETENTION_DAYS (env). See app/archive/retention.py and
ADR-002 for why raw webhook_events are purged too.
"""

import argparse
import logging
from datetime import timedelta

from sqlalchemy import func, select

from app.archive.models import Message, WebhookEvent, utcnow
from app.archive.retention import run_retention
from core.config import get_settings
from core.db import session_scope
from core.logging import configure_logging

logger = logging.getLogger(__name__)


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="purge archive data past retention")
    parser.add_argument("--dry-run", action="store_true", help="report counts, change nothing")
    args = parser.parse_args()

    cutoff = utcnow() - timedelta(days=get_settings().retention_days)
    if args.dry_run:
        with session_scope() as session:
            messages = session.scalar(
                select(func.count(Message.id)).where(Message.timestamp < cutoff)
            )
            raw = session.scalar(
                select(func.count(WebhookEvent.id)).where(WebhookEvent.received_at < cutoff)
            )
        logger.info(
            "dry-run: cutoff=%s would purge messages=%s raw_events=%s",
            cutoff.isoformat(),
            messages,
            raw,
        )
        return

    with session_scope() as session:
        audit = run_retention(session)
        logger.info(
            "retention run recorded: messages=%d statuses=%d media=%d raw=%d",
            audit.messages_purged,
            audit.statuses_purged,
            audit.media_purged,
            audit.raw_events_purged,
        )


if __name__ == "__main__":
    main()
