"""Fixture-backed webhook payload builders.

Payloads live as recorded JSON in tests/fixtures/ (fabricated +1555…
numbers only — never real customers). Builders deep-copy a fixture and
patch the fields a test varies, so the on-disk shape stays the single
source of truth for what Meta sends.
"""

import copy
import json
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).parent / "fixtures"

WABA_ID = "102290129340398"
PHONE_NUMBER_ID = "106540352242922"
DISPLAY_PHONE_NUMBER = "15550029222"
CUSTOMER_WA_ID = "15550011111"
CUSTOMER_NAME = "Test Customer"
IMAGE_MEDIA_ID = "1013859600285441"


def load_fixture(name: str) -> dict[str, Any]:
    with (FIXTURES_DIR / f"{name}.json").open() as fh:
        payload: dict[str, Any] = json.load(fh)
    return copy.deepcopy(payload)


def _value(payload: dict[str, Any]) -> dict[str, Any]:
    value: dict[str, Any] = payload["entry"][0]["changes"][0]["value"]
    return value


def text_message(
    wamid: str | None = None,
    body: str | None = None,
    timestamp: str | None = None,
    wa_id: str | None = None,
) -> dict[str, Any]:
    payload = load_fixture("inbound_text")
    message = _value(payload)["messages"][0]
    if wamid is not None:
        message["id"] = wamid
    if body is not None:
        message["text"]["body"] = body
    if timestamp is not None:
        message["timestamp"] = timestamp
    if wa_id is not None:
        message["from"] = wa_id
        _value(payload)["contacts"][0]["wa_id"] = wa_id
    return payload


def image_message(
    wamid: str | None = None,
    media_id: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    payload = load_fixture("inbound_image")
    message = _value(payload)["messages"][0]
    if wamid is not None:
        message["id"] = wamid
    if media_id is not None:
        message["image"]["id"] = media_id
    if timestamp is not None:
        message["timestamp"] = timestamp
    return payload


def status_update(
    wamid: str | None = None,
    status: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    payload = load_fixture("status_delivered")
    row = _value(payload)["statuses"][0]
    if wamid is not None:
        row["id"] = wamid
    if status is not None:
        row["status"] = status
    if timestamp is not None:
        row["timestamp"] = timestamp
    return payload


def template_status_update() -> dict[str, Any]:
    """A non-`messages` field change — normalizer skips it, raw store keeps it."""
    return load_fixture("template_status_update")
