# Phase 8 — Direct Meta Live Welcome Menu

**Status:** live test-number demo complete · **Date:** 2026-08-03

The direct Meta Cloud API path now demonstrates a real automated opening step:

```mermaid
sequenceDiagram
    participant U as WhatsApp user
    participant M as Meta Cloud API
    participant W as Signed webhook
    participant Q as Postgres queue worker
    participant A as Message archive
    U->>M: hi / hello / first text
    M->>W: messages webhook + X-Hub-Signature-256
    W->>A: Persist raw event
    W->>Q: webhook_received
    Q->>A: Normalize inbound + open 24h window
    Q->>M: Interactive RGUHS menu
    M-->>U: Three reply buttons
    M->>W: sent / delivered status
    W->>A: Archive delivery progression
```

The menu is sent only after the inbound message opens the 24-hour customer
service window. The first arbitrary text opens it; explicit greetings/menu
requests reopen it; later form answers do not. `BOT_AUTOREPLY_ENABLED` is false
by default and must be deliberately enabled in the runtime environment.

Live evidence on 2026-08-03: signed inbound text processed with no error; Graph
API v25.0 interactive send returned 200; outbound archive status reached
`delivered`.

## Gate result

- `ruff check .` clean and strict `mypy .` clean across 89 source files.
- 63 default/unit and 70 real-PostgreSQL integration tests pass.
- Live Meta message progressed from accepted to sent to delivered.
- The existing Starlette/httpx TestClient deprecation warning remains.

This phase covers only the welcome trigger and interactive menu. Button action
routing and the conversational mapping into the existing server-owned
verification lifecycle are the next increment.

Links: [[messages-send-media]] · [[webhooks-messages]] · [[Phase-7]] ·
[[ADR-002-raw-first-archive]] · [[ADR-006-complete-verification-boundaries]]

#phase8 #meta-api #bot #interactive #live-demo
