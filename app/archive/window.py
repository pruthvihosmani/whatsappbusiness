"""24-hour customer service window — the explicit state machine.

Domain rule (CLAUDE.md): free-form outbound messages are allowed ONLY
while the window is OPEN; once CLOSED, approved templates only. The window
(re)opens on every inbound customer message and expires exactly 24h later.

    CLOSED --inbound message--> OPEN (expires_at = message ts + 24h)
    OPEN   --inbound message--> OPEN (expiry extended)
    OPEN   --24h elapse------> CLOSED

`conversations.window_expires_at` is the single persisted fact; both the
processor (writer) and meta_client / bot (readers) go through here so the
rule lives in exactly one place.
"""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

WINDOW_DURATION = timedelta(hours=24)


class WindowState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


def compute_expiry(inbound_ts: datetime) -> datetime:
    """Expiry anchored to the customer's message timestamp (not our clock)."""
    return inbound_ts + WINDOW_DURATION


def window_state(expires_at: datetime | None, now: datetime | None = None) -> WindowState:
    now = now or datetime.now(UTC)
    if expires_at is not None and now < expires_at:
        return WindowState.OPEN
    return WindowState.CLOSED


def is_open(expires_at: datetime | None, now: datetime | None = None) -> bool:
    return window_state(expires_at, now) is WindowState.OPEN
