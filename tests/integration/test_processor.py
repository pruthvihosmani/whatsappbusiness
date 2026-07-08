"""Normalization: idempotency, window anchor, status ranking, event emission."""

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.archive.models import (
    Contact,
    Conversation,
    Message,
    MessageStatus,
    WebhookEvent,
)
from app.archive.processor import process_webhook_event
from app.events.queue import QueueRow
from core.db import get_session_factory
from tests.integration.whatsapp_payloads import (
    CUSTOMER_NAME,
    CUSTOMER_WA_ID,
    PHONE_NUMBER_ID,
    status_update,
    template_status_update,
    text_message,
)

pytestmark = pytest.mark.integration


def store_raw(session: Session, payload: dict[str, Any]) -> int:
    event = WebhookEvent(object=str(payload.get("object", "")), payload=payload)
    session.add(event)
    session.flush()
    return event.id


def test_text_message_normalized_and_event_emitted() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, text_message())
        result = process_webhook_event(session, event_id)

    assert result.messages_created == 1
    with factory.begin() as session:
        contact = session.scalars(select(Contact)).one()
        assert contact.wa_id == CUSTOMER_WA_ID
        assert contact.profile_name == CUSTOMER_NAME

        conversation = session.scalars(select(Conversation)).one()
        assert conversation.phone_number_id == PHONE_NUMBER_ID
        assert conversation.last_customer_message_at is not None

        message = session.scalars(select(Message)).one()
        assert message.direction == "inbound"
        assert message.message_type == "text"
        assert message.body == "Hello, I need help with my order"
        assert message.webhook_event_id == event_id

        raw = session.get(WebhookEvent, event_id)
        assert raw is not None and raw.status == "processed"

        job = session.scalars(
            select(QueueRow).where(QueueRow.event_type == "message_received")
        ).one()
        assert job.payload["payload"]["wamid"] == message.wamid


def test_reprocessing_is_idempotent() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, text_message())
        process_webhook_event(session, event_id)
    with factory.begin() as session:
        result = process_webhook_event(session, event_id)

    assert result.messages_created == 0
    assert result.messages_duplicate == 1
    with factory.begin() as session:
        assert len(session.scalars(select(Message)).all()) == 1
        assert len(session.scalars(select(Contact)).all()) == 1
        assert len(session.scalars(select(Conversation)).all()) == 1


def test_emit_events_false_publishes_nothing() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, text_message())
        process_webhook_event(session, event_id, emit_events=False)
    with factory.begin() as session:
        assert session.scalars(select(QueueRow)).all() == []


def test_status_updates_rank_gated_never_regress() -> None:
    factory = get_session_factory()
    outbound_wamid = "wamid.OUTBOUND-TEST-1"
    with factory.begin() as session:
        msg_event = store_raw(session, text_message(wamid=outbound_wamid))
        process_webhook_event(session, msg_event, emit_events=False)

        read_event = store_raw(
            session, status_update(wamid=outbound_wamid, status="read", timestamp="1751871900")
        )
        process_webhook_event(session, read_event, emit_events=False)
        # late/out-of-order "delivered" must not downgrade "read"
        late_event = store_raw(
            session,
            status_update(wamid=outbound_wamid, status="delivered", timestamp="1751871800"),
        )
        process_webhook_event(session, late_event, emit_events=False)

    with factory.begin() as session:
        message = session.scalars(
            select(Message).where(Message.wamid == outbound_wamid)
        ).one()
        assert message.delivery_status == "read"
        assert len(session.scalars(select(MessageStatus)).all()) == 2


def test_status_for_unknown_message_still_recorded() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, status_update(wamid="wamid.NEVER-SEEN"))
        result = process_webhook_event(session, event_id, emit_events=False)

    assert result.statuses_recorded == 1
    with factory.begin() as session:
        status = session.scalars(select(MessageStatus)).one()
        assert status.wamid == "wamid.NEVER-SEEN"
        assert status.detail["pricing"]["category"] == "service"
        assert session.scalars(select(Message)).all() == []


def test_duplicate_status_deduped() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        first = store_raw(session, status_update())
        process_webhook_event(session, first, emit_events=False)
        second = store_raw(session, status_update())
        result = process_webhook_event(session, second, emit_events=False)

    assert result.statuses_duplicate == 1
    with factory.begin() as session:
        assert len(session.scalars(select(MessageStatus)).all()) == 1


def test_non_messages_field_skipped_but_recorded_raw() -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        event_id = store_raw(session, template_status_update())
        result = process_webhook_event(session, event_id, emit_events=False)

    assert result.skipped_fields == ["message_template_status_update"]
    assert result.messages_created == 0
    with factory.begin() as session:
        raw = session.get(WebhookEvent, event_id)
        assert raw is not None and raw.status == "processed"
