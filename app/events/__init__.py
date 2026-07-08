"""Domain events + queue backend. This is the plugin surface: future
integrations (CRM, Slack, analytics, billing) subscribe to events here and
never reach into core code."""

from app.events.events import DEFAULT_TENANT_ID, DomainEvent, EventType
from app.events.queue import PollingQueue, QueueBackend, QueuedEvent, publish

__all__ = [
    "DEFAULT_TENANT_ID",
    "DomainEvent",
    "EventType",
    "PollingQueue",
    "QueueBackend",
    "QueuedEvent",
    "publish",
]
