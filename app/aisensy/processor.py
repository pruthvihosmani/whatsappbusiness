"""Idempotent normalization of raw AiSensy webhook deliveries."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.aisensy.models import AiSensyNotification
from app.archive.models import EVENT_PROCESSED, WebhookEvent, utcnow
from app.events import DomainEvent, EventType, publish


@dataclass(frozen=True)
class ProcessResult:
    webhook_event_id: int
    notification_id: str
    created: bool


def _required_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, (str, int)) or not str(value).strip():
        raise ValueError(f"AiSensy notification field {field!r} is required")
    return str(value)


def process_webhook_event(
    session: Session,
    webhook_event_id: int,
    *,
    emit_events: bool = True,
    api_version: str | None = None,
) -> ProcessResult:
    """Normalize one delivery; duplicate notification IDs do not re-emit."""
    event_row = session.get(WebhookEvent, webhook_event_id)
    if event_row is None or event_row.object != "aisensy_project":
        raise ValueError(f"AiSensy webhook_event {webhook_event_id} not found")

    payload = event_row.payload
    notification_id = _required_text(payload, "id")
    provider_created_at = _required_text(payload, "created_at")
    topic = _required_text(payload, "topic")
    project_id = _required_text(payload, "project_id")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("AiSensy notification field 'data' must be an object")
    delivery_attempt_value = payload.get("delivery_attempt")
    if isinstance(delivery_attempt_value, bool) or not isinstance(
        delivery_attempt_value, (str, int)
    ):
        raise ValueError("AiSensy notification delivery_attempt must be an integer")
    try:
        delivery_attempt = int(delivery_attempt_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("AiSensy notification delivery_attempt must be an integer") from exc
    if delivery_attempt < 1:
        raise ValueError("AiSensy notification delivery_attempt must be at least 1")

    inserted_id = session.execute(
        pg_insert(AiSensyNotification)
        .values(
            tenant_id=event_row.tenant_id,
            notification_id=notification_id,
            provider_created_at=provider_created_at,
            topic=topic,
            api_version=api_version,
            project_id=project_id,
            app_id=str(payload["app_id"]) if payload.get("app_id") else None,
            webhook_id=str(payload["webhook_id"]) if payload.get("webhook_id") else None,
            delivery_attempt=delivery_attempt,
            data=data,
            first_webhook_event_id=event_row.id,
            received_at=event_row.received_at,
        )
        .on_conflict_do_nothing(
            index_elements=[
                AiSensyNotification.tenant_id,
                AiSensyNotification.notification_id,
            ]
        )
        .returning(AiSensyNotification.id)
    ).scalar_one_or_none()

    created = inserted_id is not None
    if created and emit_events and topic == "message.sender.user":
        publish(
            session,
            DomainEvent(
                event_type=EventType.AISENSY_USER_MESSAGE_RECEIVED,
                tenant_id=event_row.tenant_id,
                correlation_id=event_row.correlation_id,
                payload={
                    "aisensy_notification_id": inserted_id,
                    "notification_id": notification_id,
                    "project_id": project_id,
                },
            ),
        )

    event_row.status = EVENT_PROCESSED
    event_row.processed_at = utcnow()
    event_row.error = None
    return ProcessResult(
        webhook_event_id=webhook_event_id,
        notification_id=notification_id,
        created=created,
    )
