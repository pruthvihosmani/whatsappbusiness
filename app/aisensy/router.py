"""Signed AiSensy Project Webhook callback."""

import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.aisensy.security import verify_signature
from app.archive.models import WebhookEvent
from app.events import DomainEvent, EventType, publish
from core.config import get_settings
from core.db import get_db
from core.logging import correlation_id_var

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/aisensy", tags=["webhooks"])


@router.post("")
async def receive_webhook(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Authenticate and durably stage an AiSensy notification."""
    raw_body = await request.body()
    settings = get_settings()
    if not verify_signature(
        raw_body,
        request.headers.get("x-aisensy-signature"),
        settings.aisensy_webhook_secret,
    ):
        raise HTTPException(status_code=403, detail="invalid signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.error("AiSensy webhook body failed JSON parse; dropped (len=%d)", len(raw_body))
        return {"status": "ignored"}

    header_project_id = request.headers.get("x-aisensy-project-id", "")
    payload_project_id = str(payload.get("project_id", ""))
    if (
        not settings.aisensy_project_id
        or header_project_id != settings.aisensy_project_id
        or payload_project_id != settings.aisensy_project_id
    ):
        raise HTTPException(status_code=403, detail="project mismatch")

    event_row = WebhookEvent(
        object="aisensy_project",
        payload=payload,
        signature_ok=True,
        correlation_id=correlation_id_var.get(),
    )
    session.add(event_row)
    session.flush()
    publish(
        session,
        DomainEvent(
            event_type=EventType.AISENSY_WEBHOOK_RECEIVED,
            correlation_id=correlation_id_var.get(),
            payload={
                "webhook_event_id": event_row.id,
                "api_version": request.headers.get("x-aisensy-api-version"),
            },
        ),
    )
    session.commit()
    return {"status": "received"}
