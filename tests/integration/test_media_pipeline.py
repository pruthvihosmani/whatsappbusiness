"""Media pipeline: eager download, failure isolation, replay preservation."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.archive.models import MEDIA_FAILED, MEDIA_STORED, MediaAsset, Message, WebhookEvent
from app.archive.processor import process_webhook_event
from app.archive.storage import LocalStorage
from app.meta_client import MediaInfo, MetaAPIError, MetaClient
from core.config import get_settings
from core.db import get_session_factory
from tests.payloads import IMAGE_MEDIA_ID, image_message

pytestmark = pytest.mark.integration


class FakeMetaClient(MetaClient):
    """Overrides the two media methods; never touches HTTP or settings."""

    def __init__(self, blob: bytes = b"jpeg-bytes", fail: bool = False) -> None:
        self.blob = blob
        self.fail = fail
        self.get_media_calls = 0

    def get_media(self, media_id: str) -> MediaInfo:
        self.get_media_calls += 1
        if self.fail:
            raise MetaAPIError(500, "lookaside unavailable")
        return MediaInfo(
            media_id=media_id,
            url=f"https://lookaside.test/{media_id}",
            mime_type="image/jpeg",
            sha256="deadbeef",
            file_size=len(self.blob),
        )

    def download_media(self, info: MediaInfo) -> bytes:
        if self.fail:
            raise MetaAPIError(500, "download failed")
        return self.blob


@pytest.fixture
def media_token(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Processor skips downloads without a token; give it one for these tests."""
    monkeypatch.setenv("META_ACCESS_TOKEN", "test-token")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def store_raw(session: Session, payload: dict[str, Any]) -> int:
    event = WebhookEvent(object=str(payload.get("object", "")), payload=payload)
    session.add(event)
    session.flush()
    return event.id


def test_image_message_downloads_and_stores(media_token: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    storage = LocalStorage(str(tmp_path))
    client = FakeMetaClient()
    with factory.begin() as session:
        event_id = store_raw(session, image_message())
        result = process_webhook_event(
            session, event_id, emit_events=False, media_client=client, storage=storage
        )

    assert result.messages_created == 1
    assert result.media_stored == 1
    assert result.media_failed == 0
    with factory.begin() as session:
        asset = session.scalars(select(MediaAsset)).one()
        assert asset.status == MEDIA_STORED
        assert asset.media_id == IMAGE_MEDIA_ID
        assert asset.mime_type == "image/jpeg"
        assert asset.sha256 == "deadbeef"
        assert asset.file_size == len(b"jpeg-bytes")
        # storage_path is a backend-agnostic KEY, not a filesystem path
        assert asset.storage_path == f"default/{IMAGE_MEDIA_ID}.jpg"
        assert storage.load(asset.storage_path) == b"jpeg-bytes"


def test_media_failure_never_fails_the_event(media_token: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, image_message())
        result = process_webhook_event(
            session,
            event_id,
            emit_events=False,
            media_client=FakeMetaClient(fail=True),
            storage=LocalStorage(str(tmp_path)),
        )

    assert result.messages_created == 1  # message landed despite media failure
    assert result.media_failed == 1
    with factory.begin() as session:
        asset = session.scalars(select(MediaAsset)).one()
        assert asset.status == MEDIA_FAILED
        assert asset.error is not None and "lookaside unavailable" in asset.error
        raw = session.get(WebhookEvent, event_id)
        assert raw is not None and raw.status == "processed"


def test_without_token_asset_marked_failed_not_attempted(tmp_path: Path) -> None:
    factory = get_session_factory()
    client = FakeMetaClient()
    with factory.begin() as session:
        event_id = store_raw(session, image_message())
        result = process_webhook_event(
            session,
            event_id,
            emit_events=False,
            media_client=client,
            storage=LocalStorage(str(tmp_path)),
        )

    assert result.media_failed == 1
    assert client.get_media_calls == 0
    with factory.begin() as session:
        asset = session.scalars(select(MediaAsset)).one()
        assert asset.status == MEDIA_FAILED
        assert asset.error is not None and "META_ACCESS_TOKEN" in asset.error


def test_reprocessing_never_downloads_twice(media_token: None, tmp_path: Path) -> None:
    factory = get_session_factory()
    client = FakeMetaClient()
    storage = LocalStorage(str(tmp_path))
    with factory.begin() as session:
        event_id = store_raw(session, image_message())
        process_webhook_event(
            session, event_id, emit_events=False, media_client=client, storage=storage
        )
    with factory.begin() as session:
        result = process_webhook_event(
            session, event_id, emit_events=False, media_client=client, storage=storage
        )

    assert client.get_media_calls == 1  # second pass hit ON CONFLICT and skipped
    assert result.media_stored == 0
    with factory.begin() as session:
        assert len(session.scalars(select(MediaAsset)).all()) == 1


def test_replay_preserves_download_outcome(media_token: None, tmp_path: Path) -> None:
    """Replay semantics: wiped messages rebuild; asset rows + files survive."""
    factory = get_session_factory()
    storage = LocalStorage(str(tmp_path))
    with factory.begin() as session:
        event_id = store_raw(session, image_message())
        process_webhook_event(
            session, event_id, emit_events=False, media_client=FakeMetaClient(), storage=storage
        )

    with factory.begin() as session:  # simulate the replay wipe (messages only)
        session.execute(delete(Message))
    with factory.begin() as session:
        result = process_webhook_event(session, event_id, emit_events=False, download_media=False)

    assert result.messages_created == 1
    assert result.media_stored == 0 and result.media_failed == 0
    with factory.begin() as session:
        asset = session.scalars(select(MediaAsset)).one()
        assert asset.status == MEDIA_STORED  # original outcome untouched
        assert asset.storage_path is not None and storage.exists(asset.storage_path)
