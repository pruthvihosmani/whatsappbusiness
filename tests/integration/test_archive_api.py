"""Archive read API: conversations, messages, full-text search, window state."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.archive.models import WebhookEvent
from app.archive.processor import process_webhook_event
from app.main import create_app
from core.db import get_session_factory
from tests.payloads import CUSTOMER_NAME, CUSTOMER_WA_ID, text_message

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)
STALE = NOW - timedelta(days=3)  # window long closed
SECOND_WA_ID = "15550022222"


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def ingest(session: Session, payload: dict[str, Any]) -> None:
    event = WebhookEvent(object=str(payload.get("object", "")), payload=payload)
    session.add(event)
    session.flush()
    process_webhook_event(session, event.id, emit_events=False)


def seed_two_conversations() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        ingest(
            session,
            text_message(wamid="wamid.API-1", timestamp=str(int(NOW.timestamp()))),
        )
        ingest(
            session,
            text_message(
                wamid="wamid.API-2",
                body="my blender arrived broken, I want a refund",
                timestamp=str(int(NOW.timestamp()) + 5),
            ),
        )
        ingest(
            session,
            text_message(
                wamid="wamid.API-3",
                wa_id=SECOND_WA_ID,
                timestamp=str(int(STALE.timestamp())),
            ),
        )


def test_list_conversations_with_window_state(client: TestClient) -> None:
    seed_two_conversations()
    response = client.get("/api/v1/conversations")
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2

    by_wa_id = {item["contact_wa_id"]: item for item in page["items"]}
    fresh = by_wa_id[CUSTOMER_WA_ID]
    assert fresh["contact_name"] == CUSTOMER_NAME
    assert fresh["status"] == "active"
    assert fresh["window"] == "open"
    assert fresh["window_expires_at"] is not None

    stale = by_wa_id[SECOND_WA_ID]
    assert stale["window"] == "closed"


def test_list_messages_newest_first_and_404(client: TestClient) -> None:
    seed_two_conversations()
    conversations = client.get("/api/v1/conversations").json()["items"]
    fresh_id = next(
        item["id"] for item in conversations if item["contact_wa_id"] == CUSTOMER_WA_ID
    )

    response = client.get(f"/api/v1/conversations/{fresh_id}/messages")
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2
    assert [m["wamid"] for m in page["items"]] == ["wamid.API-2", "wamid.API-1"]
    assert page["items"][0]["direction"] == "inbound"

    assert client.get("/api/v1/conversations/999999/messages").status_code == 404


def test_messages_pagination(client: TestClient) -> None:
    seed_two_conversations()
    conversations = client.get("/api/v1/conversations").json()["items"]
    fresh_id = next(
        item["id"] for item in conversations if item["contact_wa_id"] == CUSTOMER_WA_ID
    )

    first = client.get(f"/api/v1/conversations/{fresh_id}/messages?limit=1").json()
    second = client.get(f"/api/v1/conversations/{fresh_id}/messages?limit=1&offset=1").json()
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["wamid"] == "wamid.API-2"
    assert second["items"][0]["wamid"] == "wamid.API-1"


def test_full_text_search(client: TestClient) -> None:
    seed_two_conversations()

    hits = client.get("/api/v1/search", params={"q": "blender refund"}).json()
    assert hits["total"] == 1
    assert hits["items"][0]["message"]["wamid"] == "wamid.API-2"
    assert hits["items"][0]["contact_wa_id"] == CUSTOMER_WA_ID

    misses = client.get("/api/v1/search", params={"q": "nonexistent-topic"}).json()
    assert misses["total"] == 0
    assert misses["items"] == []

    assert client.get("/api/v1/search").status_code == 422  # q is required
