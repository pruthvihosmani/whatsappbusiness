"""Domain event definitions.

Core actions emit these through the queue; integrations subscribe.
Event payloads are plain dicts on purpose — the event envelope is the
stable contract, payload schemas evolve per event type.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_TENANT_ID = "default"


class EventType(StrEnum):
    # Raw webhook landed in the event store; payload = {"webhook_event_id": id}.
    # The archive worker consumes this to normalize; it is the first stage of
    # the pipeline, before per-message domain events fire.
    WEBHOOK_RECEIVED = "webhook_received"
    MESSAGE_RECEIVED = "message_received"
    MESSAGE_SENT = "message_sent"
    STATUS_CHANGED = "status_changed"
    HANDOFF_REQUESTED = "handoff_requested"
    CALL_STARTED = "call_started"
    CALL_COMPLETED = "call_completed"
    RECORDING_READY = "recording_ready"
    TRANSCRIPT_READY = "transcript_ready"
    WINDOW_OPENED = "window_opened"
    WINDOW_CLOSED = "window_closed"
    VERIFICATION_REQUEST_CREATED = "verification_request_created"
    VERIFICATION_DETAILS_UPDATED = "verification_details_updated"
    VERIFICATION_DETAILS_CONFIRMED = "verification_details_confirmed"


class DomainEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: EventType
    tenant_id: str = DEFAULT_TENANT_ID
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    correlation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
