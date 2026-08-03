"""Typed WhatsApp Cloud API client (Graph API, httpx).

Enforces the 24h-window domain rule at the client boundary: `send_text`
raises WindowClosedError unless the conversation window is open;
`send_template` is always allowed (approved templates are the only legal
channel outside the window).

Every successful send is archived (direction=outbound) and emits
`message_sent` — the archive owns ALL messages that touch our number, both
directions. Ordering note: the HTTP send happens first, then the archive
commit; if the commit fails we may have sent-but-not-archived, which later
status webhooks surface as orphan wamids in message_statuses.

Payload shapes follow the configured Graph API version
(`POST /{phone_number_id}/messages`, `GET /{media_id}`).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.archive.models import DIRECTION_OUTBOUND, Contact, Conversation, Message, utcnow
from app.archive.repo import upsert_contact, upsert_conversation
from app.archive.window import is_open
from app.events import DEFAULT_TENANT_ID, DomainEvent, EventType, publish
from core.config import Settings, get_settings
from core.db import get_session_factory


class MetaClientError(Exception):
    """Base for all client failures."""


class WindowClosedError(MetaClientError):
    """Free-form send attempted outside the 24h customer service window."""


class MetaAPIError(MetaClientError):
    def __init__(self, status_code: int, detail: Any) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Graph API error {status_code}: {detail}")


@dataclass(frozen=True)
class MediaInfo:
    media_id: str
    url: str
    mime_type: str | None
    sha256: str | None
    file_size: int | None


def window_expiry_for(
    session: Session, tenant_id: str, phone_number_id: str, wa_id: str
) -> datetime | None:
    """Window anchor for a recipient, or None if we never had an inbound."""
    return session.scalar(
        select(Conversation.window_expires_at)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(
            Contact.tenant_id == tenant_id,
            Contact.wa_id == wa_id,
            Conversation.phone_number_id == phone_number_id,
        )
    )


class MetaClient:
    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        transport: httpx.BaseTransport | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._session_factory = session_factory or get_session_factory()
        base = f"{self._settings.graph_api_base_url}/{self._settings.graph_api_version}"
        self._http = httpx.Client(
            base_url=base,
            headers={"Authorization": f"Bearer {self._settings.meta_access_token}"},
            timeout=15.0,
            transport=transport,
        )

    def _post_message(self, payload: dict[str, Any]) -> str:
        response = self._http.post(
            f"/{self._settings.meta_phone_number_id}/messages", json=payload
        )
        if response.status_code >= 400:
            detail: Any
            try:
                detail = response.json().get("error", response.text)
            except ValueError:
                detail = response.text
            raise MetaAPIError(response.status_code, detail)
        data = response.json()
        return str(data["messages"][0]["id"])

    def _archive_outbound(
        self,
        to: str,
        wamid: str,
        message_type: str,
        body: str | None,
        content: dict[str, Any],
    ) -> None:
        with self._session_factory.begin() as session:
            contact_id = upsert_contact(session, DEFAULT_TENANT_ID, to, None)
            conversation_id = upsert_conversation(
                session, DEFAULT_TENANT_ID, contact_id, self._settings.meta_phone_number_id
            )
            session.add(
                Message(
                    tenant_id=DEFAULT_TENANT_ID,
                    wamid=wamid,
                    conversation_id=conversation_id,
                    contact_id=contact_id,
                    direction=DIRECTION_OUTBOUND,
                    message_type=message_type,
                    body=body,
                    content=content,
                    timestamp=utcnow(),
                )
            )
            publish(
                session,
                DomainEvent(
                    event_type=EventType.MESSAGE_SENT,
                    tenant_id=DEFAULT_TENANT_ID,
                    payload={
                        "wamid": wamid,
                        "to": to,
                        "conversation_id": conversation_id,
                        "message_type": message_type,
                        "body": body,
                    },
                ),
            )

    def _require_open_window(self, to: str) -> None:
        with self._session_factory() as session:
            expires_at = window_expiry_for(
                session, DEFAULT_TENANT_ID, self._settings.meta_phone_number_id, to
            )
        if not is_open(expires_at):
            raise WindowClosedError(
                f"24h window closed for {to}; use send_template() instead"
            )

    # -- public API --------------------------------------------------------

    def send_text(self, to: str, body: str, preview_url: bool = False) -> str:
        """Free-form text — ONLY legal inside the 24h window (fail closed)."""
        self._require_open_window(to)
        content = {"text": {"preview_url": preview_url, "body": body}}
        wamid = self._post_message(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                **content,
            }
        )
        self._archive_outbound(to, wamid, "text", body, content)
        return wamid

    def send_interactive(self, to: str, interactive: dict[str, Any]) -> str:
        """Send an interactive object inside the 24-hour service window."""
        self._require_open_window(to)
        content = {"interactive": interactive}
        body_value = interactive.get("body", {}).get("text")
        body = str(body_value) if body_value is not None else None
        wamid = self._post_message(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "interactive",
                **content,
            }
        )
        self._archive_outbound(to, wamid, "interactive", body, content)
        return wamid

    def send_template(
        self,
        to: str,
        name: str,
        language: str = "en_US",
        components: list[dict[str, Any]] | None = None,
    ) -> str:
        """Approved template — the only legal send outside the window."""
        template: dict[str, Any] = {"name": name, "language": {"code": language}}
        if components:
            template["components"] = components
        wamid = self._post_message(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "template",
                "template": template,
            }
        )
        self._archive_outbound(to, wamid, "template", None, {"template": template})
        return wamid

    def get_media(self, media_id: str) -> MediaInfo:
        response = self._http.get(f"/{media_id}")
        if response.status_code >= 400:
            raise MetaAPIError(response.status_code, response.text)
        data = response.json()
        return MediaInfo(
            media_id=str(data.get("id", media_id)),
            url=str(data["url"]),
            mime_type=data.get("mime_type"),
            sha256=data.get("sha256"),
            file_size=int(data["file_size"]) if data.get("file_size") is not None else None,
        )

    def download_media(self, info: MediaInfo) -> bytes:
        # absolute lookaside URL; still needs the Bearer token
        response = self._http.get(info.url)
        if response.status_code >= 400:
            raise MetaAPIError(response.status_code, "media download failed")
        return response.content

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "MetaClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
