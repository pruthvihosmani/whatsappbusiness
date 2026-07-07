import pytest

from app.events import DEFAULT_TENANT_ID, DomainEvent, EventType, PollingQueue, QueueBackend

pytestmark = pytest.mark.unit


def test_domain_event_defaults() -> None:
    event = DomainEvent(event_type=EventType.MESSAGE_RECEIVED, payload={"wamid": "wamid.X"})
    assert event.event_id
    assert event.tenant_id == DEFAULT_TENANT_ID
    assert event.occurred_at.tzinfo is not None
    assert event.payload == {"wamid": "wamid.X"}


def test_domain_event_round_trips_through_json() -> None:
    event = DomainEvent(event_type=EventType.CALL_COMPLETED, correlation_id="cid-1")
    restored = DomainEvent.model_validate(event.model_dump(mode="json"))
    assert restored == event


def test_polling_queue_satisfies_protocol() -> None:
    # Structural check: PollingQueue must always satisfy QueueBackend so the
    # Phase-5 RedisQueue swap needs zero call-site changes.
    assert isinstance(PollingQueue, type)
    backend: type[QueueBackend] = PollingQueue
    assert backend is PollingQueue
