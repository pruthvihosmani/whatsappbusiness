"""Normalized, deduplicated AiSensy Project Webhook notifications."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.archive.models import utcnow
from app.events import DEFAULT_TENANT_ID
from core.db import Base


class AiSensyNotification(Base):
    """First accepted delivery of one AiSensy notification ID."""

    __tablename__ = "aisensy_notifications"
    __table_args__ = (
        CheckConstraint(
            "delivery_attempt >= 1", name="ck_aisensy_notifications_delivery_attempt"
        ),
        Index(
            "uq_aisensy_notifications_tenant_notification",
            "tenant_id",
            "notification_id",
            unique=True,
        ),
        Index("ix_aisensy_notifications_tenant_topic", "tenant_id", "topic"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    notification_id: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    topic: Mapped[str] = mapped_column(String(128), nullable=False)
    api_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    project_id: Mapped[str] = mapped_column(String(128), nullable=False)
    app_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    webhook_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    delivery_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    first_webhook_event_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "webhook_events.id",
            name="fk_aisensy_notifications_first_webhook_event_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
