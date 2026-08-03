"""Pure welcome-menu policy and Meta interactive payload.

Validated decision: show one stable RGUHS menu when a conversation starts,
allow explicit greeting/menu text to reopen it, and do not reopen it for every
later form answer.
"""

from typing import Any

WELCOME_BODY = (
    "👋 Welcome to Rajiv Gandhi University of Health Sciences Digital "
    "Degree Verification Portal.\n\nHow can I help you today?"
)

WELCOME_BUTTONS: tuple[tuple[str, str], ...] = (
    ("start_verification", "Degree Verification"),
    ("track_status", "Track Status"),
    ("contact_support", "Contact Support"),
)

_MENU_TRIGGERS = frozenset({"hi", "hello", "hey", "start", "menu"})


def should_send_welcome(
    message_type: str,
    body: str | None,
    welcome_already_sent: bool,
) -> bool:
    """Show the first menu, and allow greeting/menu text to reopen it."""
    if message_type != "text":
        return False
    if not welcome_already_sent:
        return True
    normalized = " ".join((body or "").casefold().split()).strip("!,.?")
    return normalized in _MENU_TRIGGERS or normalized.startswith(
        ("hi ", "hello ", "hey ")
    )


def build_welcome_interactive() -> dict[str, Any]:
    """Build the official Cloud API reply-button interactive object."""
    return {
        "type": "button",
        "body": {"text": WELCOME_BODY},
        "action": {
            "buttons": [
                {
                    "type": "reply",
                    "reply": {"id": button_id, "title": title},
                }
                for button_id, title in WELCOME_BUTTONS
            ]
        },
    }
