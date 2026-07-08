from typing import Any

import pytest

from app.archive.processor import extract_body

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"type": "text", "text": {"body": "hello"}}, "hello"),
        ({"type": "image", "image": {"id": "m1", "caption": "receipt"}}, "receipt"),
        ({"type": "image", "image": {"id": "m1"}}, None),
        ({"type": "button", "button": {"text": "Yes", "payload": "YES"}}, "Yes"),
        (
            {
                "type": "interactive",
                "interactive": {
                    "type": "button_reply",
                    "button_reply": {"id": "b1", "title": "Track order"},
                },
            },
            "Track order",
        ),
        (
            {
                "type": "interactive",
                "interactive": {
                    "type": "list_reply",
                    "list_reply": {"id": "l1", "title": "Support"},
                },
            },
            "Support",
        ),
        ({"type": "reaction", "reaction": {"message_id": "w1", "emoji": "👍"}}, "👍"),
        ({"type": "location", "location": {"latitude": 1.0, "longitude": 2.0}}, None),
        ({"type": "unsupported", "errors": [{"code": 131051}]}, None),
        ({"type": "text"}, None),
    ],
)
def test_extract_body(message: dict[str, Any], expected: str | None) -> None:
    assert extract_body(message) == expected
