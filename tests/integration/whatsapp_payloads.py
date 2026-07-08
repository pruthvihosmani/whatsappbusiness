"""Builders for realistic Cloud API webhook payloads.

Field structure mirrors Meta's `messages` webhook (v23.0). Phone numbers
stay in the +1555… test range — never real customer numbers.
"""

from typing import Any

WABA_ID = "102290129340398"
PHONE_NUMBER_ID = "106540352242922"
DISPLAY_PHONE_NUMBER = "15550029222"
CUSTOMER_WA_ID = "15550011111"
CUSTOMER_NAME = "Test Customer"


def wrap(value: dict[str, Any], field: str = "messages") -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": WABA_ID,
                "changes": [{"value": value, "field": field}],
            }
        ],
    }


def text_message(
    wamid: str = "wamid.HBgLMTU1NTAwMTExMTEVAgASGBQzQTBDNzY5RjA0Qzc2RTQ5RTdEAA==",
    body: str = "Hello, I need help with my order",
    timestamp: str = "1751871600",
    wa_id: str = CUSTOMER_WA_ID,
) -> dict[str, Any]:
    return wrap(
        {
            "messaging_product": "whatsapp",
            "metadata": {
                "display_phone_number": DISPLAY_PHONE_NUMBER,
                "phone_number_id": PHONE_NUMBER_ID,
            },
            "contacts": [{"profile": {"name": CUSTOMER_NAME}, "wa_id": wa_id}],
            "messages": [
                {
                    "from": wa_id,
                    "id": wamid,
                    "timestamp": timestamp,
                    "text": {"body": body},
                    "type": "text",
                }
            ],
        }
    )


def status_update(
    wamid: str = "wamid.HBgLMTU1NTAwMTExMTEVAgARGBI5QkY3MkM5RkE1Qzk3RkYwMDAA",
    status: str = "delivered",
    timestamp: str = "1751871700",
    recipient_id: str = CUSTOMER_WA_ID,
) -> dict[str, Any]:
    return wrap(
        {
            "messaging_product": "whatsapp",
            "metadata": {
                "display_phone_number": DISPLAY_PHONE_NUMBER,
                "phone_number_id": PHONE_NUMBER_ID,
            },
            "statuses": [
                {
                    "id": wamid,
                    "status": status,
                    "timestamp": timestamp,
                    "recipient_id": recipient_id,
                    "conversation": {
                        "id": "0af95f21f3ce29d92e04f6a292f7d9f5",
                        "origin": {"type": "service"},
                    },
                    "pricing": {
                        "billable": True,
                        "pricing_model": "CBP",
                        "category": "service",
                    },
                }
            ],
        }
    )


def template_status_update() -> dict[str, Any]:
    """A non-`messages` field change — normalizer must skip it, raw store keeps it."""
    return wrap(
        {"event": "APPROVED", "message_template_id": 1234567890},
        field="message_template_status_update",
    )
