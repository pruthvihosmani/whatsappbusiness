"""Normalize raw webhook events into the archive.

`process_webhook_event` is the ONLY writer of the normalized tables and is
strictly idempotent: contacts/conversations upsert, messages and statuses
insert ON CONFLICT DO NOTHING. Running it twice over the same raw event is
a no-op — this is what makes at-least-once webhook delivery and full
replay (scripts/replay_events.py) safe.

The caller owns the transaction: the worker commits per event, replay may
batch. `emit_events=False` is used during replay so rebuilding the archive
never re-triggers downstream side effects (bot replies, integrations).
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.archive.models import (
    DIRECTION_INBOUND,
    EVENT_PROCESSED,
    STATUS_RANK,
    Contact,
    Conversation,
    Message,
    MessageStatus,
    WebhookEvent,
    utcnow,
)
from app.events import DomainEvent, EventType, publish

logger = logging.getLogger(__name__)

# change.field values we normalize; everything else stays raw-only.
FIELD_MESSAGES = "messages"


@dataclass
class ProcessResult:
    webhook_event_id: int = 0
    messages_created: int = 0
    messages_duplicate: int = 0
    statuses_recorded: int = 0
    statuses_duplicate: int = 0
    contacts_upserted: int = 0
    skipped_fields: list[str] = field(default_factory=list)

    def merge(self, other: "ProcessResult") -> None:
        self.messages_created += other.messages_created
        self.messages_duplicate += other.messages_duplicate
        self.statuses_recorded += other.statuses_recorded
        self.statuses_duplicate += other.statuses_duplicate
        self.contacts_upserted += other.contacts_upserted
        self.skipped_fields.extend(other.skipped_fields)


def _parse_ts(value: Any) -> datetime:
    """Meta sends timestamps as strings of epoch seconds."""
    return datetime.fromtimestamp(int(value), tz=UTC)


def extract_body(message: dict[str, Any]) -> str | None:
    """Human-readable text for search/RAG; full fields stay in `content`."""
    mtype = message.get("type", "")
    data = message.get(mtype)
    if not isinstance(data, dict):
        return None
    if mtype == "text":
        body = data.get("body")
        return str(body) if body is not None else None
    if mtype in ("image", "video", "document", "audio"):
        caption = data.get("caption")
        return str(caption) if caption is not None else None
    if mtype == "button":
        text = data.get("text")
        return str(text) if text is not None else None
    if mtype == "interactive":
        reply = data.get("button_reply") or data.get("list_reply")
        if isinstance(reply, dict):
            title = reply.get("title")
            return str(title) if title is not None else None
        return None
    if mtype == "reaction":
        emoji = data.get("emoji")
        return str(emoji) if emoji is not None else None
    return None


def _upsert_contact(
    session: Session, tenant_id: str, wa_id: str, profile_name: str | None
) -> int:
    now = utcnow()
    stmt = pg_insert(Contact).values(
        tenant_id=tenant_id,
        wa_id=wa_id,
        profile_name=profile_name,
        created_at=now,
        updated_at=now,
    )
    set_: dict[str, Any] = {"updated_at": now}
    if profile_name is not None:
        set_["profile_name"] = stmt.excluded.profile_name  # freshest non-null name wins
    upsert = stmt.on_conflict_do_update(
        constraint="uq_contacts_tenant_wa_id", set_=set_
    ).returning(Contact.id)
    return session.execute(upsert).scalar_one()


def _upsert_conversation(
    session: Session, tenant_id: str, contact_id: int, phone_number_id: str
) -> int:
    now = utcnow()
    stmt = (
        pg_insert(Conversation)
        .values(
            tenant_id=tenant_id,
            contact_id=contact_id,
            phone_number_id=phone_number_id,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_conversations_thread",
            set_={"updated_at": now},
        )
        .returning(Conversation.id)
    )
    return session.execute(stmt).scalar_one()


def _delivery_rank_expr() -> Any:
    return case(STATUS_RANK, value=Message.delivery_status, else_=0)


def _process_messages(
    session: Session,
    event_row: WebhookEvent,
    value: dict[str, Any],
    emit_events: bool,
) -> ProcessResult:
    result = ProcessResult()
    tenant_id = event_row.tenant_id
    phone_number_id = str(value.get("metadata", {}).get("phone_number_id", ""))
    profile_names: dict[str, str | None] = {}
    for contact in value.get("contacts", []):
        wa_id = contact.get("wa_id")
        if wa_id:
            name = contact.get("profile", {}).get("name")
            profile_names[str(wa_id)] = str(name) if name is not None else None

    for message in value.get("messages", []):
        wamid = message.get("id")
        sender = message.get("from")
        if not wamid or not sender:
            logger.warning("message without id/from in event %s; skipped", event_row.id)
            continue
        sender = str(sender)
        contact_id = _upsert_contact(session, tenant_id, sender, profile_names.get(sender))
        result.contacts_upserted += 1
        conversation_id = _upsert_conversation(session, tenant_id, contact_id, phone_number_id)
        ts = _parse_ts(message.get("timestamp", 0))

        inserted = session.execute(
            pg_insert(Message)
            .values(
                tenant_id=tenant_id,
                wamid=str(wamid),
                conversation_id=conversation_id,
                contact_id=contact_id,
                direction=DIRECTION_INBOUND,
                message_type=str(message.get("type", "unknown")),
                body=extract_body(message),
                content=message,
                timestamp=ts,
                webhook_event_id=event_row.id,
                created_at=utcnow(),
            )
            .on_conflict_do_nothing(constraint="uq_messages_wamid")
            .returning(Message.id)
        ).scalar_one_or_none()

        if inserted is None:
            result.messages_duplicate += 1
            continue
        result.messages_created += 1

        # inbound customer message (re)opens the 24h service window anchor
        session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(
                last_customer_message_at=case(
                    (
                        Conversation.last_customer_message_at.is_(None),
                        ts,
                    ),
                    (Conversation.last_customer_message_at < ts, ts),
                    else_=Conversation.last_customer_message_at,
                ),
                updated_at=utcnow(),
            )
        )

        if emit_events:
            publish(
                session,
                DomainEvent(
                    event_type=EventType.MESSAGE_RECEIVED,
                    tenant_id=tenant_id,
                    correlation_id=event_row.correlation_id,
                    payload={
                        "message_id": inserted,
                        "wamid": str(wamid),
                        "conversation_id": conversation_id,
                        "contact_wa_id": sender,
                        "message_type": str(message.get("type", "unknown")),
                        "body": extract_body(message),
                        "timestamp": ts.isoformat(),
                    },
                ),
            )

    for status in value.get("statuses", []):
        wamid = status.get("id")
        status_name = status.get("status")
        if not wamid or not status_name:
            logger.warning("status without id/status in event %s; skipped", event_row.id)
            continue
        status_name = str(status_name)
        ts = _parse_ts(status.get("timestamp", 0))
        detail = {
            k: v
            for k, v in status.items()
            if k in ("conversation", "pricing", "errors", "biz_opaque_callback_data")
        }
        inserted = session.execute(
            pg_insert(MessageStatus)
            .values(
                tenant_id=tenant_id,
                wamid=str(wamid),
                status=status_name,
                timestamp=ts,
                recipient_id=str(status.get("recipient_id", "")) or None,
                detail=detail,
                is_error=status_name == "failed",
                webhook_event_id=event_row.id,
                created_at=utcnow(),
            )
            .on_conflict_do_nothing(constraint="uq_message_statuses_dedup")
            .returning(MessageStatus.id)
        ).scalar_one_or_none()

        if inserted is None:
            result.statuses_duplicate += 1
            continue
        result.statuses_recorded += 1

        # rank-gated: never regress read → delivered when webhooks arrive
        # out of order (single atomic UPDATE, safe across workers)
        new_rank = STATUS_RANK.get(status_name, 0)
        if new_rank:
            session.execute(
                update(Message)
                .where(
                    Message.wamid == str(wamid),
                    _delivery_rank_expr() < new_rank,
                )
                .values(delivery_status=status_name)
            )

    return result


def process_webhook_event(
    session: Session, webhook_event_id: int, emit_events: bool = True
) -> ProcessResult:
    """Normalize one raw event. Idempotent; caller owns the transaction."""
    event_row = session.get(WebhookEvent, webhook_event_id)
    if event_row is None:
        raise ValueError(f"webhook_event {webhook_event_id} not found")

    result = ProcessResult(webhook_event_id=webhook_event_id)
    for entry in event_row.payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") == FIELD_MESSAGES:
                value = change.get("value", {})
                result.merge(_process_messages(session, event_row, value, emit_events))
            else:
                result.skipped_fields.append(str(change.get("field")))

    event_row.status = EVENT_PROCESSED
    event_row.processed_at = utcnow()
    event_row.error = None
    return result
