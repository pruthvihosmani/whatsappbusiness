"""Archive read API (v1): conversations, messages, full-text search.

Read-only in Phase 1. Single default tenant; auth scoping + per-tenant
filtering arrive with the multi-tenancy ADR. Pagination is limit/offset —
fine at support-team scale, cursorable later without breaking the shape
(v1 responses carry `total` so clients already page defensively.)
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.archive.models import Contact, Conversation, Message
from app.archive.window import WindowState, window_state
from core.db import get_db

router = APIRouter(tags=["archive"])

MAX_PAGE = 200


class ConversationOut(BaseModel):
    id: int
    contact_wa_id: str
    contact_name: str | None
    phone_number_id: str
    status: str
    window: WindowState
    window_expires_at: datetime | None
    updated_at: datetime


class MessageOut(BaseModel):
    id: int
    wamid: str
    direction: str
    message_type: str
    body: str | None
    delivery_status: str | None
    timestamp: datetime


class ConversationPage(BaseModel):
    total: int
    items: list[ConversationOut]


class MessagePage(BaseModel):
    total: int
    items: list[MessageOut]


class SearchHit(BaseModel):
    conversation_id: int
    contact_wa_id: str
    message: MessageOut


class SearchPage(BaseModel):
    total: int
    items: list[SearchHit]


def _conversation_out(conversation: Conversation, contact: Contact) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        contact_wa_id=contact.wa_id,
        contact_name=contact.profile_name,
        phone_number_id=conversation.phone_number_id,
        status=conversation.status,
        window=window_state(conversation.window_expires_at),
        window_expires_at=conversation.window_expires_at,
        updated_at=conversation.updated_at,
    )


def _message_out(message: Message) -> MessageOut:
    return MessageOut(
        id=message.id,
        wamid=message.wamid,
        direction=message.direction,
        message_type=message.message_type,
        body=message.body,
        delivery_status=message.delivery_status,
        timestamp=message.timestamp,
    )


@router.get("/conversations")
def list_conversations(
    session: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationPage:
    total = session.scalar(select(func.count(Conversation.id))) or 0
    rows = session.execute(
        select(Conversation, Contact)
        .join(Contact, Contact.id == Conversation.contact_id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ConversationPage(
        total=total,
        items=[_conversation_out(conversation, contact) for conversation, contact in rows],
    )


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: int,
    session: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MessagePage:
    if session.get(Conversation, conversation_id) is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    base = select(Message).where(Message.conversation_id == conversation_id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    messages = session.scalars(
        base.order_by(Message.timestamp.desc(), Message.id.desc()).limit(limit).offset(offset)
    ).all()
    return MessagePage(total=total, items=[_message_out(m) for m in messages])


@router.get("/search")
def search_messages(
    session: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchPage:
    """Postgres full-text search over message bodies (websearch syntax)."""
    ts_vector = func.to_tsvector("english", func.coalesce(Message.body, ""))
    ts_query = func.websearch_to_tsquery("english", q)
    match = ts_vector.op("@@")(ts_query)

    total = session.scalar(select(func.count(Message.id)).where(match)) or 0
    rows = session.execute(
        select(Message, Contact.wa_id)
        .join(Contact, Contact.id == Message.contact_id)
        .where(match)
        .order_by(func.ts_rank(ts_vector, ts_query).desc(), Message.timestamp.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return SearchPage(
        total=total,
        items=[
            SearchHit(
                conversation_id=message.conversation_id,
                contact_wa_id=wa_id,
                message=_message_out(message),
            )
            for message, wa_id in rows
        ],
    )
