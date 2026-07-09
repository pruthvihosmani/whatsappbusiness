"""Retention purge: drop archive data older than RETENTION_DAYS.

Purges, per run: messages (by message timestamp), their media assets
(+ stored files via Storage), orphaned assets, statuses, and — critically —
the raw `webhook_events` rows themselves. Raw events hold full message
content, so a retention policy that spared them would be fiction: replay
would resurrect everything. After a purge, replay rebuilds exactly the
retained window (see ADR-002).

Every run writes a `retention_runs` audit row (compliance evidence), even
when nothing was purged. Conversations/contacts are kept: thread metadata
without bodies is not retained content; GDPR erasure of a person is the
separate scripts/erase_contact.py flow (future phase).

The caller owns the transaction; file deletion happens before commit, so a
crashed run may re-delete already-missing files next time (delete is
idempotent) — never the reverse (rows without files beat files without rows).
"""

import logging
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Delete, delete, exists, select
from sqlalchemy.orm import Session

from app.archive.models import (
    MediaAsset,
    Message,
    MessageStatus,
    RetentionRun,
    WebhookEvent,
    utcnow,
)
from app.archive.storage import LocalStorage, Storage
from core.config import get_settings

logger = logging.getLogger(__name__)


def _delete_count(session: Session, stmt: Delete) -> int:
    # Session.execute is typed Result[Any]; DELETE always yields a CursorResult
    return int(cast("CursorResult[Any]", session.execute(stmt)).rowcount)


def run_retention(
    session: Session,
    storage: Storage | None = None,
    now: datetime | None = None,
) -> RetentionRun:
    """Purge everything older than the cutoff; returns the audit row."""
    storage = storage or LocalStorage()
    now = now or utcnow()
    cutoff = now - timedelta(days=get_settings().retention_days)

    old_message_wamids = select(Message.wamid).where(Message.timestamp < cutoff)
    doomed_assets = session.scalars(
        select(MediaAsset).where(
            MediaAsset.wamid.in_(old_message_wamids)
            | (
                (MediaAsset.created_at < cutoff)
                & ~exists(select(Message.id).where(Message.wamid == MediaAsset.wamid))
            )
        )
    ).all()
    for asset in doomed_assets:
        if asset.storage_path:
            try:
                storage.delete(asset.storage_path)
            except Exception:  # file gone ≠ failed purge; rows must still go
                logger.warning("could not delete media file %s", asset.storage_path)
    media_purged = len(doomed_assets)
    if doomed_assets:
        session.execute(
            delete(MediaAsset).where(MediaAsset.id.in_([a.id for a in doomed_assets]))
        )

    statuses_purged = _delete_count(
        session, delete(MessageStatus).where(MessageStatus.timestamp < cutoff)
    )
    messages_purged = _delete_count(
        session, delete(Message).where(Message.timestamp < cutoff)
    )
    raw_events_purged = _delete_count(
        session, delete(WebhookEvent).where(WebhookEvent.received_at < cutoff)
    )

    audit = RetentionRun(
        ran_at=now,
        cutoff=cutoff,
        messages_purged=messages_purged,
        statuses_purged=statuses_purged,
        media_purged=media_purged,
        raw_events_purged=raw_events_purged,
    )
    session.add(audit)
    logger.info(
        "retention purge cutoff=%s: messages=%d statuses=%d media=%d raw=%d",
        cutoff.isoformat(),
        messages_purged,
        statuses_purged,
        media_purged,
        raw_events_purged,
    )
    return audit
