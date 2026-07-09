# 24-hour customer service window — state machine

The compliance rule that gates every outbound send: free-form messages
ONLY while the window is open; approved templates are the only legal
channel once it closes. Implemented in `app/archive/window.py` (single
source of the rule); persisted fact is `conversations.window_expires_at`
(= last inbound customer message + 24h, anchored to the **customer's**
message timestamp, not our clock).

```mermaid
stateDiagram-v2
    [*] --> CLOSED: no inbound ever\n(window_expires_at = NULL)
    CLOSED --> OPEN: inbound customer message\nexpires_at = msg ts + 24h\n→ emits window_opened
    OPEN --> OPEN: another inbound\nexpiry extended forward only
    OPEN --> CLOSED: now ≥ expires_at\n(exact boundary = CLOSED, no grace)

    note right of OPEN
        send_text() allowed
        window = "open" in archive API
    end note
    note right of CLOSED
        send_text() → WindowClosedError
        send_template() only
    end note
```

Enforcement points:
- **Writer:** the normalizer advances `window_expires_at` (monotonically —
  out-of-order webhooks can never shrink the window) and emits
  `window_opened` when a message re-opens a closed window.
- **Reader (client boundary):** `MetaClient.send_text` fails closed with
  `WindowClosedError`; `send_template` is always allowed.
- **Reader (API):** `GET /api/v1/conversations` reports `window:
  open|closed` computed at request time.

Links: [[Phase-1]] · [[messages-send-media]] · [[ADR-002-raw-first-archive]]

#phase1 #compliance #window #diagram
