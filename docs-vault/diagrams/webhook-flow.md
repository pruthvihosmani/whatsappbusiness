# Webhook ingestion & replay flow (Phase 1)

```mermaid
sequenceDiagram
    autonumber
    participant Meta as Meta Cloud API
    participant API as FastAPI /webhooks/meta
    participant DB as Postgres (webhook_events + event_queue)
    participant W as Worker (python -m app.worker)
    participant AR as Archive (contacts/conversations/messages)

    Meta->>API: POST + X-Hub-Signature-256
    API->>API: HMAC-SHA256 verify (fail closed → 403)
    API->>DB: INSERT raw payload + webhook_received job (ONE tx — outbox)
    API-->>Meta: 200 OK (< 5s, durability already guaranteed)

    loop poll (FOR UPDATE SKIP LOCKED)
        W->>DB: dequeue webhook_received
        W->>AR: upsert contact + conversation
        W->>AR: INSERT message ON CONFLICT (wamid) DO NOTHING
        W->>AR: advance window_expires_at (monotonic)
        W->>Meta: GET /{media_id} + lookaside download (media msgs, eager)
        W->>AR: media_assets outcome (stored | failed)
        W->>DB: publish message_received / window_opened / status_changed (same tx)
        W->>DB: ack job
    end

    Note over DB,AR: replay_events.py --yes wipes AR and rebuilds it<br/>from webhook_events (emit_events=False)
```

```mermaid
stateDiagram-v2
    [*] --> received: POST committed
    received --> processed: worker normalized OK
    received --> failed: handler exception (retries via lease)
    failed --> processed: later attempt succeeds
    failed --> [*]: max_attempts → job dead (raw row kept)
```

Links: [[ADR-002-raw-first-archive]] · [[Phase-1]] · [[system-overview]]

#phase1 #webhooks #diagram
