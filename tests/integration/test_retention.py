"""Retention purge: cutoff math, media files, raw events, audit trail."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.archive.models import (
    MEDIA_STORED,
    Contact,
    Conversation,
    MediaAsset,
    Message,
    RetentionRun,
    WebhookEvent,
    utcnow,
)
from app.archive.processor import process_webhook_event
from app.archive.retention import run_retention
from app.archive.storage import LocalStorage
from core.config import get_settings
from core.db import get_session_factory
from tests.payloads import text_message

pytestmark = pytest.mark.integration

RETENTION_DAYS = 30
OLD = datetime.now(UTC) - timedelta(days=90)
FRESH = datetime.now(UTC) - timedelta(days=1)


@pytest.fixture
def thirty_day_retention(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("RETENTION_DAYS", str(RETENTION_DAYS))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def ingest_text(session: Session, wamid: str, ts: datetime) -> int:
    """Store + normalize one inbound text with a controlled message timestamp."""
    payload = text_message(wamid=wamid, timestamp=str(int(ts.timestamp())))
    event = WebhookEvent(object="whatsapp_business_account", payload=payload)
    session.add(event)
    session.flush()
    process_webhook_event(session, event.id, emit_events=False)
    return event.id


def add_stored_asset(
    session: Session, storage: LocalStorage, wamid: str, media_id: str, created_at: datetime
) -> str:
    key = f"default/{media_id}.jpg"
    storage.save(key, b"old-bytes")
    session.add(
        MediaAsset(
            wamid=wamid,
            media_id=media_id,
            status=MEDIA_STORED,
            storage_path=key,
            created_at=created_at,
            updated_at=created_at,
        )
    )
    return key


def test_purge_drops_old_keeps_fresh(thirty_day_retention: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    storage = LocalStorage(str(tmp_path))
    with factory.begin() as session:
        old_event_id = ingest_text(session, "wamid.OLD-1", OLD)
        ingest_text(session, "wamid.FRESH-1", FRESH)
        old_key = add_stored_asset(session, storage, "wamid.OLD-1", "111", OLD)
        # raw event received_at defaults to now; age the old one explicitly
        old_event = session.get(WebhookEvent, old_event_id)
        assert old_event is not None
        old_event.received_at = OLD

    with factory.begin() as session:
        audit = run_retention(session, storage=storage)
        assert audit.messages_purged == 1
        assert audit.media_purged == 1
        assert audit.raw_events_purged == 1

    with factory.begin() as session:
        remaining = session.scalars(select(Message.wamid)).all()
        assert remaining == ["wamid.FRESH-1"]
        assert session.scalars(select(MediaAsset)).all() == []
        assert not storage.exists(old_key)
        raw_left = session.scalars(select(WebhookEvent)).all()
        assert len(raw_left) == 1  # the fresh delivery survives
        # thread metadata is intentionally retained (not content)
        assert len(session.scalars(select(Contact)).all()) == 1
        assert len(session.scalars(select(Conversation)).all()) == 1


def test_orphaned_old_asset_purged(thirty_day_retention: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    storage = LocalStorage(str(tmp_path))
    with factory.begin() as session:
        key = add_stored_asset(session, storage, "wamid.NO-MESSAGE", "222", OLD)

    with factory.begin() as session:
        audit = run_retention(session, storage=storage)
        assert audit.media_purged == 1

    with factory.begin() as session:
        assert session.scalars(select(MediaAsset)).all() == []
    assert not storage.exists(key)


def test_missing_file_does_not_abort_purge(thirty_day_retention: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    storage = LocalStorage(str(tmp_path))
    with factory.begin() as session:
        key = add_stored_asset(session, storage, "wamid.GONE-FILE", "333", OLD)
    storage.delete(key)  # file vanished out-of-band

    with factory.begin() as session:
        audit = run_retention(session, storage=storage)
        assert audit.media_purged == 1  # row still purged


def test_audit_row_written_even_when_nothing_purged(
    thirty_day_retention: None, tmp_path: Path
) -> None:
    factory = get_session_factory()
    now = utcnow()
    with factory.begin() as session:
        audit = run_retention(session, storage=LocalStorage(str(tmp_path)), now=now)
        assert audit.messages_purged == 0
        assert audit.raw_events_purged == 0
        assert audit.cutoff == now - timedelta(days=RETENTION_DAYS)

    with factory.begin() as session:
        assert len(session.scalars(select(RetentionRun)).all()) == 1
