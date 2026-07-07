"""PollingQueue integration tests. Need Postgres: `docker compose up -d`."""

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.events import DomainEvent, EventType
from app.events.queue import STATUS_DEAD, PollingQueue, QueueRow
from core.db import Base, get_engine, get_session_factory

pytestmark = pytest.mark.integration


@pytest.fixture()
def session_factory() -> sessionmaker[Session]:
    engine = get_engine()
    Base.metadata.create_all(engine)
    factory = get_session_factory()
    with factory.begin() as session:
        session.query(QueueRow).delete()
    return factory


def test_enqueue_dequeue_ack_cycle(session_factory: sessionmaker[Session]) -> None:
    queue = PollingQueue(session_factory)
    event = DomainEvent(event_type=EventType.MESSAGE_RECEIVED, payload={"wamid": "wamid.A"})

    queue.enqueue(event)
    claimed = queue.dequeue(batch_size=10)
    assert len(claimed) == 1
    assert claimed[0].event == event
    assert claimed[0].attempts == 1

    # in_flight rows are invisible until the lease expires
    assert queue.dequeue(batch_size=10) == []

    queue.ack(claimed[0].receipt)
    with session_factory.begin() as session:
        assert session.query(QueueRow).count() == 0


def test_dead_letter_keeps_row_with_reason(session_factory: sessionmaker[Session]) -> None:
    queue = PollingQueue(session_factory)
    queue.enqueue(DomainEvent(event_type=EventType.MESSAGE_SENT))
    [claimed] = queue.dequeue()

    queue.dead_letter(claimed.receipt, "handler exploded")
    with session_factory.begin() as session:
        row = session.get(QueueRow, int(claimed.receipt))
        assert row is not None
        assert row.status == STATUS_DEAD
        assert row.last_error == "handler exploded"


def test_expired_lease_gets_reclaimed_until_max_attempts(
    session_factory: sessionmaker[Session],
) -> None:
    queue = PollingQueue(session_factory, visibility_timeout=timedelta(seconds=0), max_attempts=2)
    queue.enqueue(DomainEvent(event_type=EventType.HANDOFF_REQUESTED))

    assert len(queue.dequeue()) == 1  # attempt 1
    assert len(queue.dequeue()) == 1  # attempt 2 (lease expired instantly)
    assert queue.dequeue() == []  # attempt 3 > max_attempts=2 -> dead

    with session_factory.begin() as session:
        row = session.query(QueueRow).one()
        assert row.status == STATUS_DEAD
