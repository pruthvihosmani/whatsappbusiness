# Meta Webhooks — `messages` field (Cloud API)

Our endpoints (Phase 1, `app/webhooks/router.py`):

| Verb | Path | Purpose |
|------|------|---------|
| GET  | `/api/v1/webhooks/whatsapp` | Subscription handshake: echo `hub.challenge` iff `hub.mode=subscribe` and `hub.verify_token` matches `WEBHOOK_VERIFY_TOKEN` |
| POST | `/api/v1/webhooks/whatsapp` | Signed event delivery: raw-first persist + async processing |

## Signature
Header `X-Hub-Signature-256: sha256=<hexdigest>` = HMAC-SHA256 of the **raw
request body bytes** keyed with the App Secret (`META_APP_SECRET`).
Validate with a constant-time compare; 403 on any mismatch. Never parse
before verifying. Fail closed when the secret is unset.

## Payload shape we normalize
```json
{
  "object": "whatsapp_business_account",
  "entry": [{
    "id": "<WABA_ID>",
    "changes": [{
      "field": "messages",
      "value": {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "…", "phone_number_id": "…"},
        "contacts": [{"profile": {"name": "…"}, "wa_id": "…"}],
        "messages": [{"from": "…", "id": "wamid.…", "timestamp": "<epoch-s>",
                       "type": "text|image|interactive|…", "text": {"body": "…"}}],
        "statuses": [{"id": "wamid.…", "status": "sent|delivered|read|failed",
                       "timestamp": "<epoch-s>", "recipient_id": "…",
                       "conversation": {"id": "…", "origin": {"type": "…"}},
                       "pricing": {"billable": true, "category": "…"}}]
      }
    }]
  }]
}
```

Notes verified against the research report ([[WhatsApp-Research-Report]]):
- `wamid` is globally unique → our dedup key (`messages.wamid` unique).
- Timestamps are strings of epoch **seconds**.
- `messages[]` and `statuses[]` are independent; a value may carry either.
- Other `field` values (e.g. `message_template_status_update`) are kept in
  the raw store but not normalized yet.
- Delivery is at-least-once; Meta retries on non-200 with backoff and can
  disable the subscription if we keep failing — hence raw-first + async.
- Media messages carry a media `id` (no bytes); downloading via
  `GET /<MEDIA_ID>` is a Phase 3+ concern (`meta_client`).

Links: [[ADR-002-raw-first-archive]] · [[Phase-1]] · [[webhook-flow]]

#phase1 #webhooks #meta-api
