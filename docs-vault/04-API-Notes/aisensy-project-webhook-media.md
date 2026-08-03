# AiSensy Project Webhook and Media API

Implemented callback: `POST /webhooks/aisensy`.

## Authentication and project binding

The callback verifies the official headers before parsing or storing JSON:

| Header | Use |
|---|---|
| `X-AiSensy-Signature` | Hex HMAC-SHA256 of the exact raw body, keyed by `AISENSY_WEBHOOK_SECRET` |
| `X-AiSensy-API-Version` | Provider payload version; retained in the queued delivery envelope for diagnostics |
| `X-AiSensy-Project-Id` | Must equal both `AISENSY_PROJECT_ID` and the signed body `project_id` |

Missing configuration, an invalid signature, or a project mismatch fails
closed with `403` and stores nothing. An authenticated delivery is committed to
`webhook_events` with its transactional queue job before the callback returns
`200`.

## Delivery and deduplication

AiSensy documents at-least-once delivery, retries after approximately five
minutes, and possible out-of-order notifications. The worker therefore inserts
the first delivery into `aisensy_notifications`, unique on
`(tenant_id, notification_id)`. Duplicate deliveries remain in the raw event
store for audit but do not re-emit `aisensy_user_message_received`.
The normalized row references its first raw delivery with `ON DELETE CASCADE`,
so the existing raw-event retention purge also removes the AiSensy message
content.

The subscribed topic for applicant messages is `message.sender.user`.
Processing is asynchronous; the request path performs no media download or
verification work.

## Get Media By ID

`AiSensyClient.get_media(project_id, media_id)` calls:

```http
POST https://apis.aisensy.com/project-apis/v1/project/{project_id}/get-media
X-AiSensy-Project-API-Pwd: <project API password>
Content-Type: application/json

{"id":"<media-id>","responseType":"arraybuffer"}
```

The return value contains the binary bytes, `Content-Type`, and
`Content-Length`. The client refuses to send if
`AISENSY_PROJECT_API_PASSWORD` is unset. The API Campaign Key is a different
credential and must not be substituted.

## Known live boundary

The official Message schema enumerates `IMAGE`, `VIDEO`, `FILE`, `AUDIO`, and
`STICKER`, but its `message_content` union only documents Text, Quick Reply,
and Room Message. The generated Get Media request example also conflicts with
the endpoint body schema. Consequently the code accepts an explicit media ID
but does not guess where that ID appears in an inbound file notification.

Live acceptance requires:

1. PRO Project API and Project Webhook entitlement.
2. A Project API password and webhook shared secret stored locally.
3. One signed `message.sender.user` delivery for a PDF and one for a JPEG/PNG.
4. Approval of the Flow Builder attribute drift: Gmail is captured, while the
   backend details contract currently requires college name.

Once the real file-message mapping is approved, the adapter may pass its media
ID to the guarded [[verification-documents]] command. That command performs the
download, byte validation, durable storage, audit write, and workflow
transition; the webhook callback itself remains fast and raw-first.

Official references:

- [Project API Reference](https://aisensy.stoplight.io/docs/project-api/148ae20b9d310-project-api-reference)
- [Project Webhook](https://aisensy.stoplight.io/docs/project-api/56ea5a8f1cc9a-project-webhook)
- [Get Media By ID](https://aisensy.stoplight.io/docs/project-api/loctdb1emwz6g-get-media-by-id)
- [Message schema](https://aisensy.stoplight.io/docs/project-api/b0a159f38c6ab-message)

Links: [[ADR-004-aisensy-provider-boundary]] · [[Phase-2]] · [[Phase-3]] ·
[[verification-requests]] · [[verification-documents]]

#phase2 #aisensy #webhooks #media
