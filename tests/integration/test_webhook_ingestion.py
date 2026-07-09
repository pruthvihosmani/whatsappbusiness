"""POST ingestion: signature gate, raw-first persistence, transactional outbox."""

import hashlib
import hmac
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.archive.models import WebhookEvent
from app.events.queue import QueueRow
from app.main import create_app
from core.config import get_settings
from core.db import session_scope
from tests.payloads import text_message

pytestmark = pytest.mark.integration

APP_SECRET = "integration-test-secret"
PATH = "/webhooks/meta"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def post_signed(client: TestClient, payload: dict[str, Any], secret: str = APP_SECRET) -> Any:
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        PATH,
        content=body,
        headers={"content-type": "application/json", "x-hub-signature-256": signature},
    )


def test_valid_post_persists_raw_and_enqueues_job(client: TestClient) -> None:
    payload = text_message()
    response = post_signed(client, payload)
    assert response.status_code == 200
    assert response.json() == {"status": "received"}

    with session_scope() as session:
        event = session.scalars(select(WebhookEvent)).one()
        assert event.payload == payload
        assert event.object == "whatsapp_business_account"
        assert event.status == "received"
        assert event.signature_ok is True
        assert event.correlation_id

        job = session.scalars(select(QueueRow)).one()
        assert job.event_type == "webhook_received"
        assert job.payload["payload"]["webhook_event_id"] == event.id


def test_invalid_signature_rejected_and_nothing_stored(client: TestClient) -> None:
    response = post_signed(client, text_message(), secret="wrong-secret")
    assert response.status_code == 403

    with session_scope() as session:
        assert session.scalars(select(WebhookEvent)).all() == []
        assert session.scalars(select(QueueRow)).all() == []


def test_missing_signature_rejected(client: TestClient) -> None:
    response = client.post(PATH, json=text_message())
    assert response.status_code == 403


def test_at_least_once_delivery_appends_raw_twice(client: TestClient) -> None:
    payload = text_message()
    assert post_signed(client, payload).status_code == 200
    assert post_signed(client, payload).status_code == 200

    with session_scope() as session:
        # the raw store keeps duplicates; dedup happens at message level
        assert len(session.scalars(select(WebhookEvent)).all()) == 2
        assert len(session.scalars(select(QueueRow)).all()) == 2
