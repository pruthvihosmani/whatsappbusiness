import pytest

from app.bot.welcome import build_welcome_interactive, should_send_welcome

pytestmark = pytest.mark.unit


def test_first_arbitrary_text_opens_welcome_menu() -> None:
    assert should_send_welcome("text", "I need help", welcome_already_sent=False)


def test_greeting_reopens_existing_welcome_menu() -> None:
    assert should_send_welcome("text", "Hello!", welcome_already_sent=True)
    assert should_send_welcome("text", "hi there", welcome_already_sent=True)


def test_form_answer_does_not_reopen_existing_menu() -> None:
    assert not should_send_welcome("text", "Karthik R", welcome_already_sent=True)
    assert not should_send_welcome("interactive", "Degree Verification", True)


def test_welcome_payload_has_three_valid_reply_buttons() -> None:
    interactive = build_welcome_interactive()
    assert interactive["type"] == "button"
    buttons = interactive["action"]["buttons"]
    assert len(buttons) == 3
    assert [button["reply"]["id"] for button in buttons] == [
        "start_verification",
        "track_status",
        "contact_support",
    ]
    assert all(len(button["reply"]["title"]) <= 20 for button in buttons)
