"""AiSensy signed webhook ingestion through the public callback."""

import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.aisensy.models import AiSensyNotification
from app.aisensy.processor import process_webhook_event
from app.archive.models import WebhookEvent
from app.archive.retention import run_retention
from app.archive.storage import LocalStorage
from app.events import PollingQueue
from app.events.queue import QueueRow
from app.main import create_app
from app.worker import run_once
from core.config import get_settings
from core.db import get_session_factory, session_scope
from tests.payloads import load_fixture

pytestmark = pytest.mark.integration

WEBHOOK_SECRET = "integration-aisensy-webhook-secret"
PROJECT_ID = "project-test-1"
PATH = "/webhooks/aisensy"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("AISENSY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setenv("AISENSY_PROJECT_ID", PROJECT_ID)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def post_signed(client: TestClient, payload: dict[str, Any]) -> Any:
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        PATH,
        content=body,
        headers={
            "content-type": "application/json",
            "x-aisensy-signature": signature,
            "x-aisensy-api-version": "1.0",
            "x-aisensy-project-id": PROJECT_ID,
        },
    )


def test_invalid_signature_is_rejected_without_persistence(client: TestClient) -> None:
    payload = load_fixture("aisensy_user_message")
    body = json.dumps(payload, separators=(",", ":")).encode()

    response = client.post(
        PATH,
        content=body,
        headers={
            "content-type": "application/json",
            "x-aisensy-signature": "0" * 64,
            "x-aisensy-project-id": PROJECT_ID,
        },
    )

    assert response.status_code == 403
    with session_scope() as session:
        assert session.scalars(select(WebhookEvent)).all() == []
        assert session.scalars(select(QueueRow)).all() == []


def test_project_mismatch_is_rejected_without_persistence(client: TestClient) -> None:
    payload = load_fixture("aisensy_user_message")
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()

    response = client.post(
        PATH,
        content=body,
        headers={
            "content-type": "application/json",
            "x-aisensy-signature": signature,
            "x-aisensy-project-id": "another-project",
        },
    )

    assert response.status_code == 403
    with session_scope() as session:
        assert session.scalars(select(WebhookEvent)).all() == []
        assert session.scalars(select(QueueRow)).all() == []


def test_valid_notification_is_persisted_and_enqueued(client: TestClient) -> None:
    payload = load_fixture("aisensy_user_message")

    response = post_signed(client, payload)

    assert response.status_code == 200
    assert response.json() == {"status": "received"}
    with session_scope() as session:
        event = session.scalars(
            select(WebhookEvent).where(WebhookEvent.object == "aisensy_project")
        ).one()
        assert event.payload == payload
        assert event.signature_ok is True

        job = session.scalars(select(QueueRow)).one()
        assert job.event_type == "aisensy_webhook_received"
        assert job.payload["payload"]["webhook_event_id"] == event.id


def test_duplicate_delivery_normalizes_once(client: TestClient) -> None:
    payload = load_fixture("aisensy_user_message")
    assert post_signed(client, payload).status_code == 200
    assert post_signed(client, payload).status_code == 200

    with session_scope() as session:
        raw_events = session.scalars(
            select(WebhookEvent)
            .where(WebhookEvent.object == "aisensy_project")
            .order_by(WebhookEvent.id)
        ).all()
        assert len(raw_events) == 2

        first = process_webhook_event(session, raw_events[0].id, emit_events=False)
        second = process_webhook_event(session, raw_events[1].id, emit_events=False)
        session.commit()

        assert first.created is True
        assert second.created is False
        notification = session.scalars(select(AiSensyNotification)).one()
        assert notification.notification_id == payload["id"]
        assert notification.topic == "message.sender.user"
        assert notification.project_id == PROJECT_ID
        assert notification.data == payload["data"]


def test_worker_normalizes_user_message_notification(client: TestClient) -> None:
    assert post_signed(client, load_fixture("aisensy_user_message")).status_code == 200

    handled = run_once(PollingQueue(get_session_factory()))

    assert handled == 2
    with session_scope() as session:
        notification = session.scalars(select(AiSensyNotification)).one()
        assert notification.topic == "message.sender.user"
        assert notification.api_version == "1.0"
        assert session.scalars(select(QueueRow)).all() == []


def test_retention_removes_normalized_notification_with_raw_delivery(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    assert post_signed(client, load_fixture("aisensy_user_message")).status_code == 200
    now = datetime.now(UTC)
    with session_scope() as session:
        raw_event = session.scalars(select(WebhookEvent)).one()
        process_webhook_event(session, raw_event.id, emit_events=False)
        raw_event.received_at = now - timedelta(days=60)
        session.commit()

    monkeypatch.setenv("RETENTION_DAYS", "30")
    get_settings.cache_clear()
    with get_session_factory().begin() as session:
        run_retention(session, storage=LocalStorage(str(tmp_path)), now=now)

    with session_scope() as session:
        assert session.scalars(select(WebhookEvent)).all() == []
        assert session.scalars(select(AiSensyNotification)).all() == []
