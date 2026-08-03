"""MetaClient: window gate, sends archived as outbound, media metadata."""

import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.archive.models import DIRECTION_OUTBOUND, Message, WebhookEvent
from app.archive.processor import process_webhook_event
from app.bot.welcome import WELCOME_BODY, build_welcome_interactive
from app.events.queue import QueueRow
from app.meta_client import MetaAPIError, MetaClient, WindowClosedError
from core.config import Settings
from core.db import get_session_factory
from tests.payloads import CUSTOMER_WA_ID, PHONE_NUMBER_ID, text_message

pytestmark = pytest.mark.integration

SENT_WAMID = "wamid.SENT-TEST-1"
MESSAGES_PATH = f"/v23.0/{PHONE_NUMBER_ID}/messages"


class RecordingHandler:
    def __init__(self, status_code: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.status_code = status_code

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status_code >= 400:
            return httpx.Response(
                self.status_code, json={"error": {"message": "template not found"}}
            )
        if request.url.host == "lookaside.test":
            return httpx.Response(200, content=b"media-bytes")
        if request.url.path == MESSAGES_PATH:
            return httpx.Response(
                200,
                json={
                    "messaging_product": "whatsapp",
                    "contacts": [{"wa_id": CUSTOMER_WA_ID}],
                    "messages": [{"id": SENT_WAMID}],
                },
            )
        # GET /{media_id} — Graph returns file_size as a JSON number-in-string
        return httpx.Response(
            200,
            json={
                "id": request.url.path.rsplit("/", 1)[-1],
                "url": "https://lookaside.test/abc",
                "mime_type": "image/jpeg",
                "sha256": "cafebabe",
                "file_size": "77",
            },
        )


def make_client(handler: RecordingHandler) -> MetaClient:
    settings = Settings(
        meta_access_token="test-token",
        meta_phone_number_id=PHONE_NUMBER_ID,
        graph_api_base_url="https://graph.test",
        graph_api_version="v23.0",
    )
    return MetaClient(
        session_factory=get_session_factory(),
        transport=httpx.MockTransport(handler),
        settings=settings,
    )


def open_window(session: Session) -> None:
    """Recent inbound from the customer opens the 24h window."""
    now_ts = str(int(datetime.now(UTC).timestamp()))
    payload = text_message(wamid="wamid.INBOUND-OPENER", timestamp=now_ts)
    event = WebhookEvent(object="whatsapp_business_account", payload=payload)
    session.add(event)
    session.flush()
    process_webhook_event(session, event.id, emit_events=False)


def sent_body(handler: RecordingHandler) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(handler.requests[-1].content)
    return body


def test_send_text_inside_window_archives_outbound() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        open_window(session)

    handler = RecordingHandler()
    with make_client(handler) as client:
        wamid = client.send_text(CUSTOMER_WA_ID, "Your order shipped today")

    assert wamid == SENT_WAMID
    request = handler.requests[-1]
    assert request.url.path == MESSAGES_PATH
    assert request.headers["authorization"] == "Bearer test-token"
    body = sent_body(handler)
    assert body["type"] == "text"
    assert body["to"] == CUSTOMER_WA_ID
    assert body["text"]["body"] == "Your order shipped today"

    with factory.begin() as session:
        outbound = session.scalars(select(Message).where(Message.wamid == SENT_WAMID)).one()
        assert outbound.direction == DIRECTION_OUTBOUND
        assert outbound.message_type == "text"
        assert outbound.body == "Your order shipped today"
        job = session.scalars(
            select(QueueRow).where(QueueRow.event_type == "message_sent")
        ).one()
        assert job.payload["payload"]["wamid"] == SENT_WAMID


def test_send_text_outside_window_fails_closed() -> None:
    handler = RecordingHandler()
    with (
        make_client(handler) as client,
        pytest.raises(WindowClosedError, match="use send_template"),
    ):
        client.send_text(CUSTOMER_WA_ID, "too late")

    assert handler.requests == []  # rejected before any HTTP
    with get_session_factory().begin() as session:
        assert session.scalars(select(Message)).all() == []


def test_send_template_allowed_outside_window() -> None:
    handler = RecordingHandler()
    with make_client(handler) as client:
        wamid = client.send_template(
            CUSTOMER_WA_ID,
            "order_update",
            components=[{"type": "body", "parameters": [{"type": "text", "text": "42"}]}],
        )

    assert wamid == SENT_WAMID
    body = sent_body(handler)
    assert body["type"] == "template"
    assert body["template"]["name"] == "order_update"
    assert body["template"]["language"] == {"code": "en_US"}

    with get_session_factory().begin() as session:
        outbound = session.scalars(select(Message)).one()
        assert outbound.message_type == "template"
        assert outbound.content["template"]["name"] == "order_update"


def test_send_interactive_inside_window_archives_outbound() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        open_window(session)

    handler = RecordingHandler()
    interactive = build_welcome_interactive()
    with make_client(handler) as client:
        wamid = client.send_interactive(CUSTOMER_WA_ID, interactive)

    assert wamid == SENT_WAMID
    body = sent_body(handler)
    assert body["type"] == "interactive"
    assert body["interactive"] == interactive

    with factory.begin() as session:
        outbound = session.scalars(select(Message).where(Message.wamid == SENT_WAMID)).one()
        assert outbound.direction == DIRECTION_OUTBOUND
        assert outbound.message_type == "interactive"
        assert outbound.body == WELCOME_BODY
        assert outbound.content == {"interactive": interactive}


def test_graph_error_raises_and_archives_nothing() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        open_window(session)

    handler = RecordingHandler(status_code=400)
    with make_client(handler) as client, pytest.raises(MetaAPIError) as excinfo:
        client.send_text(CUSTOMER_WA_ID, "will fail")

    assert excinfo.value.status_code == 400
    assert "template not found" in str(excinfo.value)
    with factory.begin() as session:
        outbound = session.scalars(
            select(Message).where(Message.direction == DIRECTION_OUTBOUND)
        ).all()
        assert outbound == []


def test_get_media_and_download() -> None:
    handler = RecordingHandler()
    with make_client(handler) as client:
        info = client.get_media("9999")
        assert info.media_id == "9999"
        assert info.mime_type == "image/jpeg"
        assert info.sha256 == "cafebabe"
        assert info.file_size == 77
        assert client.download_media(info) == b"media-bytes"

    # download hits the absolute lookaside URL, still authorized
    assert handler.requests[-1].url.host == "lookaside.test"
    assert handler.requests[-1].headers["authorization"] == "Bearer test-token"
