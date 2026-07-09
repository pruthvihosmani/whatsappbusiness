"""WhatsApp webhook endpoints: verification handshake + raw-first ingestion.

Domain rules enforced here (see CLAUDE.md):
- respond 200 OK in < 5s → we only validate, persist raw, enqueue; all
  normalization happens async in the worker;
- persist the RAW payload BEFORE any processing (commit is the durability
  point, and it happens before the 200 goes out);
- validate X-Hub-Signature-256 on every POST, 403 on failure (fail closed,
  invalid payloads are never stored — an attacker must not fill the store).
"""

import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.archive.models import WebhookEvent
from app.events import DomainEvent, EventType, publish
from app.webhooks.security import verify_signature
from core.config import get_settings
from core.db import get_db
from core.logging import correlation_id_var

logger = logging.getLogger(__name__)

# Meta callback URL — infra-facing like /healthz, so unversioned by design;
# the /api/v1 invariant applies to OUR public API, not Meta's callback.
router = APIRouter(prefix="/webhooks/meta", tags=["webhooks"])


@router.get("", response_class=PlainTextResponse)
async def verify_webhook(
    hub_mode: Annotated[str, Query(alias="hub.mode")] = "",
    hub_verify_token: Annotated[str, Query(alias="hub.verify_token")] = "",
    hub_challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> str:
    """Meta subscription handshake: echo hub.challenge iff the token matches."""
    settings = get_settings()
    if (
        hub_mode == "subscribe"
        and settings.webhook_verify_token
        and hub_verify_token == settings.webhook_verify_token
    ):
        return hub_challenge
    raise HTTPException(status_code=403, detail="verification failed")


@router.post("")
async def receive_webhook(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    raw_body = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    if not verify_signature(raw_body, signature, get_settings().meta_app_secret):
        raise HTTPException(status_code=403, detail="invalid signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        # Signed-but-unparseable should not exist; 200 anyway so Meta does
        # not retry-storm us, but log loudly.
        logger.error("webhook body failed JSON parse; dropped (len=%d)", len(raw_body))
        return {"status": "ignored"}

    event_row = WebhookEvent(
        object=str(payload.get("object", "")),
        payload=payload,
        signature_ok=True,  # invalid signatures 403'd above, never stored
        correlation_id=correlation_id_var.get(),
    )
    session.add(event_row)
    session.flush()  # assign event_row.id for the job payload
    publish(
        session,
        DomainEvent(
            event_type=EventType.WEBHOOK_RECEIVED,
            correlation_id=correlation_id_var.get(),
            payload={"webhook_event_id": event_row.id},
        ),
    )
    # Durability point: raw event + its processing job commit atomically
    # (transactional outbox) BEFORE the 200 is returned.
    session.commit()
    return {"status": "received"}
