# Graph API — Send Messages & Fetch Media

Client: `app/meta_client/client.py` (`MetaClient`, httpx). Payload shapes
follow the configured Graph version. The direct Meta demo was validated live
against Graph v25.0 on 2026-08-03.

## Send (POST `/{PHONE_NUMBER_ID}/messages`)

| Kind | Legal when | Client method |
|------|-----------|---------------|
| Free-form text | 24h window OPEN only | `send_text(to, body)` — raises `WindowClosedError` otherwise (fail closed) |
| Interactive reply buttons | 24h window OPEN only | `send_interactive(to, interactive)` — same fail-closed window gate |
| Approved template | always | `send_template(to, name, language, components)` |

```json
{"messaging_product": "whatsapp", "recipient_type": "individual",
 "to": "<wa_id>", "type": "interactive",
 "interactive": {"type": "button", "body": {"text": "…"},
 "action": {"buttons": [{"type": "reply",
 "reply": {"id": "start_verification", "title": "Degree Verification"}}]}}}
```
```json
{"messaging_product": "whatsapp", "recipient_type": "individual",
 "to": "<wa_id>", "type": "text", "text": {"preview_url": false, "body": "…"}}
```
```json
{"messaging_product": "whatsapp", "recipient_type": "individual",
 "to": "<wa_id>", "type": "template",
 "template": {"name": "…", "language": {"code": "en_US"}, "components": […]}}
```
Response: `{"messages": [{"id": "wamid.…"}]}` — that `wamid` is archived
immediately (direction=outbound) and later matched by status webhooks.
Errors come back as `{"error": {...}}` with 4xx/5xx → `MetaAPIError`.

Every successful send is written to the archive **after** the HTTP call;
a crash between send and commit shows up later as an orphan `wamid` in
`message_statuses` (indexed, not an FK — by design).

## Media (GET `/{MEDIA_ID}` → lookaside URL)

1. `GET /{MEDIA_ID}` (Bearer token) → `{"url": "<lookaside>", "mime_type",
   "sha256", "file_size"}`. **The URL expires within minutes.**
2. `GET <lookaside-url>` — still needs the Bearer token — returns bytes.
3. Normalizer stores under key `{tenant_id}/{media_id}{ext}` via the
   Storage protocol and records the outcome in `media_assets`
   (see [[ADR-003-data-lifecycle]]).

Gotchas:
- `file_size` arrives as a **string** in the JSON — cast before use.
- WhatsApp voice notes are `audio/ogg`; `mimetypes` guesses `.oga`, we
  override to `.ogg` (`_EXTENSION_OVERRIDES` in the processor).
- Download eagerly at ingest — replay can never re-fetch (E2EE + expiry).

The RGUHS welcome policy lives in `app/bot/welcome.py`. It shows the menu for
the first inbound text and reopens it for explicit greetings (`hi`, `hello`,
`hey`, `start`, `menu`) without trapping later form answers in a menu loop.

Links: [[webhooks-messages]] · [[ADR-003-data-lifecycle]] · [[window-state-machine]] · [[Phase-1]] · [[Phase-8]]

#phase1 #phase8 #meta-api #media #sending
