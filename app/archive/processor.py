"""Normalize raw webhook events into the archive.

`process_webhook_event` is the ONLY writer of the normalized tables and is
strictly idempotent: contacts/conversations upsert, messages / statuses /
media assets insert ON CONFLICT DO NOTHING. Running it twice over the same
raw event is a no-op — this is what makes at-least-once webhook delivery
and full replay (scripts/replay_events.py) safe.

The caller owns the transaction: the worker commits per event, replay may
batch. Replay flags: `emit_events=False` (rebuilds must never re-trigger
bot replies or integrations) and `download_media=False` (Meta media URLs
are long expired; the files on disk, keyed by media_id, survive replay).

Media is downloaded HERE, eagerly — the lookaside URLs expire in minutes,
so lazy download is not an option. A media failure never fails the event:
the message row still lands; the asset row records the error.
"""

import logging
import mimetypes
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.archive.models import (
    DIRECTION_INBOUND,
    EVENT_PROCESSED,
    MEDIA_FAILED,
    MEDIA_PENDING,
    MEDIA_STORED,
    MEDIA_TYPES,
    STATUS_RANK,
    Conversation,
    MediaAsset,
    Message,
    MessageStatus,
    WebhookEvent,
    utcnow,
)
from app.archive.repo import upsert_contact, upsert_conversation
from app.archive.storage import LocalStorage, Storage
from app.archive.window import compute_expiry
from app.events import DomainEvent, EventType, publish
from app.meta_client import MetaClient
from core.config import get_settings

logger = logging.getLogger(__name__)

# change.field values we normalize; everything else stays raw-only.
FIELD_MESSAGES = "messages"

_EXTENSION_OVERRIDES = {
    "audio/ogg": ".ogg",  # WhatsApp voice notes; mimetypes guesses .oga
    "image/webp": ".webp",
}


@dataclass
class ProcessResult:
    webhook_event_id: int = 0
    messages_created: int = 0
    messages_duplicate: int = 0
    statuses_recorded: int = 0
    statuses_duplicate: int = 0
    contacts_upserted: int = 0
    media_stored: int = 0
    media_failed: int = 0
    skipped_fields: list[str] = field(default_factory=list)

    def merge(self, other: "ProcessResult") -> None:
        self.messages_created += other.messages_created
        self.messages_duplicate += other.messages_duplicate
        self.statuses_recorded += other.statuses_recorded
        self.statuses_duplicate += other.statuses_duplicate
        self.contacts_upserted += other.contacts_upserted
        self.media_stored += other.media_stored
        self.media_failed += other.media_failed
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


def _extension_for(mime_type: str | None) -> str:
    if not mime_type:
        return ""
    bare = mime_type.split(";")[0].strip()
    return _EXTENSION_OVERRIDES.get(bare) or mimetypes.guess_extension(bare) or ""


def _delivery_rank_expr() -> Any:
    return case(STATUS_RANK, value=Message.delivery_status, else_=0)


class Normalizer:
    """One normalization pass; carries the injectable media dependencies."""

    def __init__(
        self,
        emit_events: bool = True,
        download_media: bool = True,
        media_client: MetaClient | None = None,
        storage: Storage | None = None,
    ) -> None:
        self._emit_events = emit_events
        self._download_media = download_media
        self._media_client = media_client
        self._storage = storage

    # media client + storage are lazy: text-only traffic never needs them
    def _client(self) -> MetaClient:
        if self._media_client is None:
            self._media_client = MetaClient()
        return self._media_client

    def _store(self) -> Storage:
        if self._storage is None:
            self._storage = LocalStorage()
        return self._storage

    def process(self, session: Session, webhook_event_id: int) -> ProcessResult:
        event_row = session.get(WebhookEvent, webhook_event_id)
        if event_row is None:
            raise ValueError(f"webhook_event {webhook_event_id} not found")

        result = ProcessResult(webhook_event_id=webhook_event_id)
        for entry in event_row.payload.get("entry", []):
            for change in entry.get("changes", []):
                if change.get("field") == FIELD_MESSAGES:
                    value = change.get("value", {})
                    self._process_value(session, event_row, value, result)
                else:
                    result.skipped_fields.append(str(change.get("field")))

        event_row.status = EVENT_PROCESSED
        event_row.processed_at = utcnow()
        event_row.error = None
        return result

    def _process_value(
        self,
        session: Session,
        event_row: WebhookEvent,
        value: dict[str, Any],
        result: ProcessResult,
    ) -> None:
        tenant_id = event_row.tenant_id
        phone_number_id = str(value.get("metadata", {}).get("phone_number_id", ""))
        profile_names: dict[str, str | None] = {}
        for contact in value.get("contacts", []):
            wa_id = contact.get("wa_id")
            if wa_id:
                name = contact.get("profile", {}).get("name")
                profile_names[str(wa_id)] = str(name) if name is not None else None

        for message in value.get("messages", []):
            self._process_message(
                session, event_row, message, tenant_id, phone_number_id, profile_names, result
            )
        for status in value.get("statuses", []):
            self._process_status(session, event_row, status, tenant_id, result)

    def _process_message(
        self,
        session: Session,
        event_row: WebhookEvent,
        message: dict[str, Any],
        tenant_id: str,
        phone_number_id: str,
        profile_names: dict[str, str | None],
        result: ProcessResult,
    ) -> None:
        wamid = message.get("id")
        sender = message.get("from")
        if not wamid or not sender:
            logger.warning("message without id/from in event %s; skipped", event_row.id)
            return
        sender = str(sender)
        contact_id = upsert_contact(session, tenant_id, sender, profile_names.get(sender))
        result.contacts_upserted += 1
        conversation_id = upsert_conversation(session, tenant_id, contact_id, phone_number_id)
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
            return
        result.messages_created += 1

        self._advance_window(session, conversation_id, ts)
        self._ensure_media_asset(session, event_row, message, str(wamid), tenant_id, result)

        if self._emit_events:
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

    def _advance_window(self, session: Session, conversation_id: int, ts: datetime) -> None:
        """Inbound customer message (re)opens the 24h service window."""
        expiry = compute_expiry(ts)
        previous = session.scalar(
            select(Conversation.window_expires_at).where(Conversation.id == conversation_id)
        )
        session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(
                window_expires_at=case(
                    (Conversation.window_expires_at.is_(None), expiry),
                    (Conversation.window_expires_at < expiry, expiry),
                    else_=Conversation.window_expires_at,
                ),
                updated_at=utcnow(),
            )
        )
        window_was_closed = previous is None or previous <= ts
        if self._emit_events and window_was_closed:
            publish(
                session,
                DomainEvent(
                    event_type=EventType.WINDOW_OPENED,
                    payload={
                        "conversation_id": conversation_id,
                        "window_expires_at": expiry.isoformat(),
                    },
                ),
            )

    def _ensure_media_asset(
        self,
        session: Session,
        event_row: WebhookEvent,
        message: dict[str, Any],
        wamid: str,
        tenant_id: str,
        result: ProcessResult,
    ) -> None:
        mtype = str(message.get("type", ""))
        if mtype not in MEDIA_TYPES:
            return
        data = message.get(mtype)
        if not isinstance(data, dict) or not data.get("id"):
            return
        media_id = str(data["id"])
        mime_type = data.get("mime_type")

        asset_id = session.execute(
            pg_insert(MediaAsset)
            .values(
                tenant_id=tenant_id,
                wamid=wamid,
                media_id=media_id,
                mime_type=mime_type,
                sha256=data.get("sha256"),
                status=MEDIA_PENDING,
                webhook_event_id=event_row.id,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            .on_conflict_do_nothing(constraint="uq_media_assets_wamid")
            .returning(MediaAsset.id)
        ).scalar_one_or_none()
        if asset_id is None or not self._download_media:
            return

        asset = session.get(MediaAsset, asset_id)
        assert asset is not None  # inserted two statements ago
        if not get_settings().meta_access_token:
            asset.status = MEDIA_FAILED
            asset.error = "META_ACCESS_TOKEN unset; download skipped"
            result.media_failed += 1
            return
        try:
            info = self._client().get_media(media_id)
            blob = self._client().download_media(info)
            key = f"{tenant_id}/{media_id}{_extension_for(info.mime_type or mime_type)}"
            self._store().save(key, blob)
            # storage_path holds the backend-agnostic KEY (S3 object key
            # semantics), not a filesystem path — retention deletes by key.
            asset.storage_path = key
            asset.mime_type = info.mime_type or mime_type
            asset.sha256 = info.sha256 or asset.sha256
            asset.file_size = info.file_size if info.file_size is not None else len(blob)
            asset.status = MEDIA_STORED
            asset.error = None
            result.media_stored += 1
        except Exception as exc:  # media failure must never fail the event
            logger.warning("media download failed for %s: %s", media_id, exc)
            asset.status = MEDIA_FAILED
            asset.error = str(exc)[:1024]
            result.media_failed += 1

    def _process_status(
        self,
        session: Session,
        event_row: WebhookEvent,
        status: dict[str, Any],
        tenant_id: str,
        result: ProcessResult,
    ) -> None:
        wamid = status.get("id")
        status_name = status.get("status")
        if not wamid or not status_name:
            logger.warning("status without id/status in event %s; skipped", event_row.id)
            return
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
            return
        result.statuses_recorded += 1

        # rank-gated: never regress read → delivered when webhooks arrive
        # out of order (single atomic UPDATE, safe across workers)
        new_rank = STATUS_RANK.get(status_name, 0)
        if new_rank:
            session.execute(
                update(Message)
                .where(Message.wamid == str(wamid), _delivery_rank_expr() < new_rank)
                .values(delivery_status=status_name)
            )
        if self._emit_events:
            publish(
                session,
                DomainEvent(
                    event_type=EventType.STATUS_CHANGED,
                    tenant_id=tenant_id,
                    correlation_id=event_row.correlation_id,
                    payload={
                        "wamid": str(wamid),
                        "status": status_name,
                        "recipient_id": status.get("recipient_id"),
                        "timestamp": ts.isoformat(),
                        "is_error": status_name == "failed",
                    },
                ),
            )


def process_webhook_event(
    session: Session,
    webhook_event_id: int,
    emit_events: bool = True,
    download_media: bool = True,
    media_client: MetaClient | None = None,
    storage: Storage | None = None,
) -> ProcessResult:
    """Normalize one raw event. Idempotent; caller owns the transaction."""
    normalizer = Normalizer(
        emit_events=emit_events,
        download_media=download_media,
        media_client=media_client,
        storage=storage,
    )
    return normalizer.process(session, webhook_event_id)
