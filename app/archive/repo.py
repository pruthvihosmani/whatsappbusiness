"""Shared write-path helpers for the archive (used by processor + meta_client).

Both upserts are atomic ON CONFLICT statements targeting NAMED constraints
(see ADR-002) so concurrent workers can never race a duplicate row.
"""

from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.archive.models import Contact, Conversation, utcnow


def upsert_contact(
    session: Session, tenant_id: str, wa_id: str, profile_name: str | None
) -> int:
    now = utcnow()
    stmt = pg_insert(Contact).values(
        tenant_id=tenant_id,
        wa_id=wa_id,
        profile_name=profile_name,
        created_at=now,
        updated_at=now,
    )
    set_: dict[str, Any] = {"updated_at": now}
    if profile_name is not None:
        set_["profile_name"] = stmt.excluded.profile_name  # freshest non-null name wins
    upsert = stmt.on_conflict_do_update(
        constraint="uq_contacts_tenant_wa_id", set_=set_
    ).returning(Contact.id)
    return session.execute(upsert).scalar_one()


def upsert_conversation(
    session: Session, tenant_id: str, contact_id: int, phone_number_id: str
) -> int:
    now = utcnow()
    stmt = (
        pg_insert(Conversation)
        .values(
            tenant_id=tenant_id,
            contact_id=contact_id,
            phone_number_id=phone_number_id,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(constraint="uq_conversations_thread", set_={"updated_at": now})
        .returning(Conversation.id)
    )
    return session.execute(stmt).scalar_one()
