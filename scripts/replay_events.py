"""Rebuild the normalized archive from the append-only webhook_events store.

Proves the event-store invariant: the normalized tables are always
disposable. Wipes contacts/conversations/messages/message_statuses, then
re-processes every raw event in arrival order with emit_events=False (a
replay must never re-trigger bot replies or integrations) and
download_media=False (Meta media URLs die within minutes of delivery).

media_assets is deliberately NOT wiped: a download outcome (storage key,
sha256, stored/failed) is external state that cannot be rebuilt from the
event store — wiping it would orphan the files on disk. Existing asset
rows survive via ON CONFLICT DO NOTHING; missing ones (fresh DB restore)
are recreated as `pending` for operators to reconcile against MEDIA_DIR.

Usage:
    python -m scripts.replay_events --yes        # actually do it
    python -m scripts.replay_events              # dry-run: print counts only
"""

import argparse
import logging

from sqlalchemy import delete, func, select

from app.archive.models import (
    EVENT_RECEIVED,
    Contact,
    Conversation,
    Message,
    MessageStatus,
    WebhookEvent,
)
from app.archive.processor import ProcessResult, process_webhook_event
from core.db import session_scope
from core.logging import configure_logging

logger = logging.getLogger(__name__)


def replay() -> ProcessResult:
    total = ProcessResult()
    with session_scope() as session:
        # children first (FKs also cascade, but explicit order is self-documenting);
        # media_assets is preserved — see module docstring
        session.execute(delete(MessageStatus))
        session.execute(delete(Message))
        session.execute(delete(Conversation))
        session.execute(delete(Contact))
        # reset processing state so statuses reflect the rebuild
        for row in session.scalars(select(WebhookEvent).order_by(WebhookEvent.id)):
            row.status = EVENT_RECEIVED
            row.processed_at = None
            result = process_webhook_event(
                session, row.id, emit_events=False, download_media=False
            )
            total.merge(result)
    return total


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="rebuild archive from webhook_events")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm: WIPES normalized archive tables before rebuilding",
    )
    args = parser.parse_args()

    with session_scope() as session:
        raw_count = session.scalar(select(func.count(WebhookEvent.id)))
    if not args.yes:
        logger.info(
            "dry-run: would wipe archive and replay %s raw events; rerun with --yes",
            raw_count or 0,
        )
        return

    total = replay()
    logger.info(
        "replay complete: messages=%d (dup=%d) statuses=%d (dup=%d) contacts=%d",
        total.messages_created,
        total.messages_duplicate,
        total.statuses_recorded,
        total.statuses_duplicate,
        total.contacts_upserted,
    )


if __name__ == "__main__":
    main()
