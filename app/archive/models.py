"""Archive schema: raw event store + normalized conversation archive.

`webhook_events` is the append-only source of truth (raw-first invariant:
the raw payload is committed BEFORE any processing). Everything in the
normalized tables (contacts / conversations / messages / message_statuses)
can be wiped and rebuilt from it via scripts/replay_events.py — a schema
change that breaks replay is a wrong schema change.

Dedup happens at the message level: Meta delivers webhooks at-least-once,
so `messages.wamid` carries a unique index and inserts are
ON CONFLICT DO NOTHING. The event store itself keeps duplicates; replay
stays idempotent because of the message-level constraint.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.events.events import DEFAULT_TENANT_ID
from core.db import Base

# webhook_events processing states
EVENT_RECEIVED = "received"
EVENT_PROCESSED = "processed"
EVENT_FAILED = "failed"

# media asset states
MEDIA_PENDING = "pending"
MEDIA_STORED = "stored"
MEDIA_FAILED = "failed"

# conversation bot-participation states (Phase 2 uses needs_human)
CONVERSATION_ACTIVE = "active"
CONVERSATION_NEEDS_HUMAN = "needs_human"

# message types that carry a downloadable media id
MEDIA_TYPES = frozenset({"image", "audio", "video", "document", "sticker"})

# message direction
DIRECTION_INBOUND = "inbound"
DIRECTION_OUTBOUND = "outbound"

# Delivery-status progression for outbound messages. Meta may deliver
# status webhooks out of order; we only advance `messages.status` when the
# incoming status outranks the stored one. "failed" is terminal.
STATUS_RANK: dict[str, int] = {"sent": 1, "delivered": 2, "read": 3, "failed": 4}


def utcnow() -> datetime:
    return datetime.now(UTC)


class WebhookEvent(Base):
    """Append-only raw webhook store. Never updated except processing state."""

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    object: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, index=True, default=EVENT_RECEIVED
    )
    # Always True for stored rows today (invalid signatures are rejected with
    # 403 and never stored); kept explicit per spec so forensics can prove it.
    signature_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True, default=utcnow
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("tenant_id", "wa_id", name="uq_contacts_tenant_wa_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    wa_id: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class Conversation(Base):
    """One thread per (tenant, contact, business phone number).

    This is OUR archive thread, not Meta's 24h billing "conversation".
    `window_expires_at` = last inbound customer message + 24h; the window
    state machine (app/archive/window.py) reads it to decide free-form vs
    template-only sending.
    """

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "contact_id", "phone_number_id", name="uq_conversations_thread"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    contact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    phone_number_id: Mapped[str] = mapped_column(String(32), nullable=False)
    window_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Phase 2: bot participation flag (active | needs_human); archive-only in Phase 1.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("wamid", name="uq_messages_wamid"),
        Index("ix_messages_thread_ts", "tenant_id", "conversation_id", "timestamp"),
        Index(
            "ix_messages_body_fts",
            text("to_tsvector('english', coalesce(body, ''))"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    # Globally unique message id from Meta — THE dedup key (at-least-once webhooks).
    wamid: Mapped[str] = mapped_column(String(255), nullable=False)
    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    # Meta message type stored as-is (text, image, interactive, …) — no enum
    # constraint so new types never break ingestion.
    message_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # Extracted human-readable text (body / caption / button title) for
    # search + RAG; full type-specific fields live in `content`.
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Latest delivery status for outbound messages (rank-gated updates).
    delivery_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Provenance: which raw event first produced this row (SET NULL when raw
    # events are pruned by retention).
    webhook_event_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("webhook_events.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class MessageStatus(Base):
    """Append-only delivery-status history for outbound messages.

    Keyed by wamid (not FK to messages): a status can arrive before the
    message row exists — e.g. replies sent via the Graph API before the
    echo/store path lands in Phase 2. Retried webhooks dedup on
    (wamid, status, timestamp).
    """

    __tablename__ = "message_statuses"
    __table_args__ = (
        UniqueConstraint("wamid", "status", "timestamp", name="uq_message_statuses_dedup"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    wamid: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recipient_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Meta's conversation/pricing objects + errors array, kept verbatim for
    # billing analytics and failure forensics.
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_error: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    webhook_event_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("webhook_events.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class MediaAsset(Base):
    """One downloadable attachment per media message.

    Meta media URLs expire within minutes, so the processor downloads
    eagerly (never lazily) and records the outcome here. Replay recreates
    these rows but never re-downloads — the original URL is long dead; the
    file on disk (keyed by media_id) survives independently.
    """

    __tablename__ = "media_assets"
    __table_args__ = (UniqueConstraint("wamid", name="uq_media_assets_wamid"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    wamid: Mapped[str] = mapped_column(String(255), nullable=False)
    media_id: Mapped[str] = mapped_column(String(128), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=MEDIA_PENDING)
    error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    webhook_event_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("webhook_events.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class RetentionRun(Base):
    """Audit row per retention purge run (compliance evidence)."""

    __tablename__ = "retention_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    messages_purged: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    statuses_purged: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    media_purged: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    raw_events_purged: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
