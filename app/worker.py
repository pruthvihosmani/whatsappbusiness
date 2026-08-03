"""Queue worker: drains the event queue and dispatches to handlers.

Run: `python -m app.worker` (loops) or `python -m app.worker --once`
(single drain pass — used by tests and the demo script).

Retry model: a handler exception leaves the job in flight; the visibility
lease expires and PollingQueue re-delivers, up to max_attempts, after which
the row goes dead. Each failed attempt also marks the webhook_event row
`failed` (in its own transaction) so operators can see stuck events with
plain SQL.
"""

import argparse
import logging
import time
from collections.abc import Callable

from sqlalchemy import select

from app.aisensy.processor import process_webhook_event as process_aisensy_webhook_event
from app.archive.models import DIRECTION_OUTBOUND, EVENT_FAILED, Message, WebhookEvent, utcnow
from app.archive.processor import process_webhook_event
from app.bot.welcome import WELCOME_BODY, build_welcome_interactive, should_send_welcome
from app.events import DomainEvent, EventType, PollingQueue, QueueBackend
from app.meta_client import MetaClient
from core.config import get_settings
from core.db import get_session_factory
from core.logging import configure_logging, correlation_id_var, new_correlation_id

logger = logging.getLogger(__name__)

Handler = Callable[[DomainEvent], None]


def handle_webhook_received(event: DomainEvent) -> None:
    webhook_event_id = int(event.payload["webhook_event_id"])
    factory = get_session_factory()
    session = factory()
    try:
        result = process_webhook_event(session, webhook_event_id, emit_events=True)
        session.commit()
        logger.info(
            "processed webhook_event=%d messages=%d dup=%d statuses=%d",
            webhook_event_id,
            result.messages_created,
            result.messages_duplicate,
            result.statuses_recorded,
        )
    except Exception as exc:
        session.rollback()
        with factory.begin() as errsession:
            row = errsession.get(WebhookEvent, webhook_event_id)
            if row is not None:
                row.status = EVENT_FAILED
                row.error = str(exc)[:1024]
                row.processed_at = utcnow()
        raise
    finally:
        session.close()


def handle_aisensy_webhook_received(event: DomainEvent) -> None:
    """Normalize one signed AiSensy delivery and deduplicate by notification ID."""
    webhook_event_id = int(event.payload["webhook_event_id"])
    factory = get_session_factory()
    session = factory()
    try:
        api_version_value = event.payload.get("api_version")
        result = process_aisensy_webhook_event(
            session,
            webhook_event_id,
            emit_events=True,
            api_version=str(api_version_value) if api_version_value is not None else None,
        )
        session.commit()
        logger.info(
            "processed AiSensy webhook_event=%d notification=%s created=%s",
            webhook_event_id,
            result.notification_id,
            result.created,
        )
    except Exception as exc:
        session.rollback()
        with factory.begin() as errsession:
            row = errsession.get(WebhookEvent, webhook_event_id)
            if row is not None:
                row.status = EVENT_FAILED
                row.error = str(exc)[:1024]
                row.processed_at = utcnow()
        raise
    finally:
        session.close()


def handle_message_received(event: DomainEvent) -> None:
    """Send the RGUHS menu for a new conversation or explicit greeting."""
    if not get_settings().bot_autoreply_enabled:
        return

    message_type = str(event.payload.get("message_type", ""))
    body_value = event.payload.get("body")
    body = str(body_value) if body_value is not None else None
    conversation_id = int(event.payload["conversation_id"])

    factory = get_session_factory()
    with factory() as session:
        welcome_already_sent = (
            session.scalar(
                select(Message.id)
                .where(
                    Message.tenant_id == event.tenant_id,
                    Message.conversation_id == conversation_id,
                    Message.direction == DIRECTION_OUTBOUND,
                    Message.message_type == "interactive",
                    Message.body == WELCOME_BODY,
                )
                .limit(1)
            )
            is not None
        )

    if not should_send_welcome(message_type, body, welcome_already_sent):
        return

    recipient_value = event.payload.get("contact_wa_id")
    if not recipient_value:
        raise ValueError("message_received event missing contact_wa_id")
    with MetaClient() as client:
        client.send_interactive(str(recipient_value), build_welcome_interactive())


def handle_no_subscribers(event: DomainEvent) -> None:
    """Phase 1: domain events have no subscribers yet — log and move on.

    The queue is transient transport; the durable record already lives in
    webhook_events, so acking here loses nothing.
    """
    logger.debug("no subscriber for %s (event_id=%s)", event.event_type, event.event_id)


HANDLERS: dict[EventType, Handler] = {
    EventType.WEBHOOK_RECEIVED: handle_webhook_received,
    EventType.MESSAGE_RECEIVED: handle_message_received,
    EventType.AISENSY_WEBHOOK_RECEIVED: handle_aisensy_webhook_received,
}


def run_once(queue: QueueBackend, batch_size: int = 10) -> int:
    """Single drain pass; returns number of jobs handled (acked)."""
    handled = 0
    while True:
        batch = queue.dequeue(batch_size=batch_size)
        if not batch:
            return handled
        for queued in batch:
            event = queued.event
            token = correlation_id_var.set(event.correlation_id or new_correlation_id())
            try:
                HANDLERS.get(event.event_type, handle_no_subscribers)(event)
                queue.ack(queued.receipt)
                handled += 1
            except Exception:
                logger.exception(
                    "handler failed for %s attempt=%d (lease will retry)",
                    event.event_type,
                    queued.attempts,
                )
            finally:
                correlation_id_var.reset(token)


def run_forever(poll_interval: float = 1.0) -> None:
    queue = PollingQueue(get_session_factory())
    logger.info("worker started (poll_interval=%.1fs)", poll_interval)
    try:
        while True:
            if run_once(queue) == 0:
                time.sleep(poll_interval)
    except KeyboardInterrupt:
        logger.info("worker stopped")


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="event queue worker")
    parser.add_argument("--once", action="store_true", help="drain queue once and exit")
    parser.add_argument("--poll-interval", type=float, default=1.0)
    args = parser.parse_args()
    if args.once:
        handled = run_once(PollingQueue(get_session_factory()))
        logger.info("drained queue: %d job(s) handled", handled)
    else:
        run_forever(args.poll_interval)


if __name__ == "__main__":
    main()
