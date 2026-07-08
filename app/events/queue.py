"""QueueBackend protocol + PollingQueue (Postgres) implementation.

All async work flows through QueueBackend. Swapping PollingQueue for
RedisQueue (Phase 5) must require zero call-site changes.

PollingQueue semantics:
- enqueue: insert row status=pending.
- dequeue: claim up to batch_size due rows with FOR UPDATE SKIP LOCKED
  (safe under concurrent workers), mark in_flight with a visibility
  lease. Rows whose lease expired are re-claimed; rows exceeding
  max_attempts go dead automatically.
- ack: delete the row (queue is transient transport; webhook_events /
  call_events remain the append-only sources of truth).
- dead_letter: keep the row, status=dead, with the failure reason.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import DateTime, Integer, String, delete, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from app.events.events import DEFAULT_TENANT_ID, DomainEvent
from core.db import Base

STATUS_PENDING = "pending"
STATUS_IN_FLIGHT = "in_flight"
STATUS_DEAD = "dead"


class QueueRow(Base):
    __tablename__ = "event_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, default=DEFAULT_TENANT_ID
    )
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, index=True, default=STATUS_PENDING
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)


@dataclass(frozen=True)
class QueuedEvent:
    receipt: str
    attempts: int
    event: DomainEvent


def publish(session: Session, event: DomainEvent) -> None:
    """Transactional outbox: stage `event` inside the caller's transaction.

    Use this when the event must be atomic with other writes (e.g. the
    raw-first webhook insert) — the event becomes visible to workers only
    when the caller's transaction commits, so a crash can never leave a
    committed row without its processing job (or vice versa).
    """
    now = datetime.now(UTC)
    session.add(
        QueueRow(
            tenant_id=event.tenant_id,
            event_id=event.event_id,
            event_type=event.event_type.value,
            payload=event.model_dump(mode="json"),
            status=STATUS_PENDING,
            attempts=0,
            available_at=now,
            created_at=now,
        )
    )


class QueueBackend(Protocol):
    def enqueue(self, event: DomainEvent) -> None: ...

    def dequeue(self, batch_size: int = 1) -> list[QueuedEvent]: ...

    def ack(self, receipt: str) -> None: ...

    def dead_letter(self, receipt: str, reason: str) -> None: ...


class PollingQueue:
    """Postgres-backed queue (v1). See module docstring for semantics."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        visibility_timeout: timedelta = timedelta(minutes=5),
        max_attempts: int = 5,
    ) -> None:
        self._session_factory = session_factory
        self._visibility_timeout = visibility_timeout
        self._max_attempts = max_attempts

    def enqueue(self, event: DomainEvent) -> None:
        with self._session_factory.begin() as session:
            publish(session, event)

    def dequeue(self, batch_size: int = 1) -> list[QueuedEvent]:
        now = datetime.now(UTC)
        claimed: list[QueuedEvent] = []
        with self._session_factory.begin() as session:
            stmt = (
                select(QueueRow)
                .where(
                    or_(
                        QueueRow.status == STATUS_PENDING,
                        QueueRow.status == STATUS_IN_FLIGHT,
                    ),
                    QueueRow.available_at <= now,
                )
                .order_by(QueueRow.id)
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
            for row in session.scalars(stmt):
                row.attempts += 1
                if row.attempts > self._max_attempts:
                    row.status = STATUS_DEAD
                    row.last_error = f"exceeded max_attempts={self._max_attempts}"
                    continue
                row.status = STATUS_IN_FLIGHT
                row.available_at = now + self._visibility_timeout
                claimed.append(
                    QueuedEvent(
                        receipt=str(row.id),
                        attempts=row.attempts,
                        event=DomainEvent.model_validate(row.payload),
                    )
                )
        return claimed

    def ack(self, receipt: str) -> None:
        with self._session_factory.begin() as session:
            session.execute(delete(QueueRow).where(QueueRow.id == int(receipt)))

    def dead_letter(self, receipt: str, reason: str) -> None:
        with self._session_factory.begin() as session:
            row = session.get(QueueRow, int(receipt))
            if row is not None:
                row.status = STATUS_DEAD
                row.last_error = reason[:1024]
