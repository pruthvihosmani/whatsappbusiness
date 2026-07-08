"""End-to-end pipeline (ingest → worker → archive) and full replay."""

import hashlib
import hmac
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.archive.models import Contact, Message, WebhookEvent
from app.events import DomainEvent, EventType, PollingQueue
from app.events.queue import QueueRow
from app.main import create_app
from app.worker import run_once
from core.config import get_settings
from core.db import get_session_factory, session_scope
from scripts.replay_events import replay
from tests.integration.whatsapp_payloads import status_update, text_message

pytestmark = pytest.mark.integration

APP_SECRET = "integration-test-secret"
PATH = "/api/v1/webhooks/whatsapp"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def post_signed(client: TestClient, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    response = client.post(
        PATH,
        content=body,
        headers={"content-type": "application/json", "x-hub-signature-256": signature},
    )
    assert response.status_code == 200


def test_pipeline_ingest_worker_archive(client: TestClient) -> None:
    payload = text_message()
    post_signed(client, payload)
    post_signed(client, payload)  # Meta retry: same body delivered twice
    post_signed(client, status_update())

    handled = run_once(PollingQueue(get_session_factory()))
    # 3 webhook_received + 1 message_received (dedup killed the second) +
    # 0 for the status event (statuses emit no domain event in Phase 1)
    assert handled == 4

    with session_scope() as session:
        assert len(session.scalars(select(Message)).all()) == 1
        events = session.scalars(select(WebhookEvent)).all()
        assert {e.status for e in events} == {"processed"}
        assert session.scalars(select(QueueRow)).all() == []  # fully drained


def test_worker_leaves_failed_job_for_retry() -> None:
    queue = PollingQueue(get_session_factory())
    queue.enqueue(
        DomainEvent(
            event_type=EventType.WEBHOOK_RECEIVED,
            payload={"webhook_event_id": 999_999},  # does not exist
        )
    )
    handled = run_once(queue)
    assert handled == 0
    with session_scope() as session:
        job = session.scalars(select(QueueRow)).one()
        assert job.status == "in_flight"  # lease will expire and retry
        assert job.attempts == 1


def test_replay_rebuilds_identical_archive(client: TestClient) -> None:
    post_signed(client, text_message())
    post_signed(client, text_message(wamid="wamid.SECOND", body="Another question"))
    post_signed(client, status_update())
    run_once(PollingQueue(get_session_factory()))

    with session_scope() as session:
        messages_before = {
            (m.wamid, m.body) for m in session.scalars(select(Message))
        }
        # sabotage the archive to prove the rebuild is total
        # (deleting contacts cascades conversations + messages)
        session.execute(delete(Message))
        session.execute(delete(Contact))

    result = replay()
    assert result.messages_created == 2
    assert result.statuses_recorded == 1

    with session_scope() as session:
        messages_after = {
            (m.wamid, m.body) for m in session.scalars(select(Message))
        }
        assert messages_after == messages_before
        # replay must not re-emit domain events
        assert session.scalars(select(QueueRow)).all() == []
