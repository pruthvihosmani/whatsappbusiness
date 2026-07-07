# System Overview

End-to-end message + call flow. Source of truth for the architecture picture;
embed/update as phases land.

```mermaid
flowchart LR
    U[WhatsApp User] -->|message| META[Meta WhatsApp Cloud API]
    META -->|webhook POST\nX-Hub-Signature-256| WH[/api/v1 webhook/]
    WH -->|1. persist RAW\nwebhook_events| DB[(Postgres 16\n+ pgvector)]
    WH -->|2. enqueue| Q[QueueBackend\nPollingQueue]
    Q --> W[Async worker]
    W -->|dedup wamid,\nnormalize| DB
    W -->|RAG query| BOT[LangGraph bot]
    BOT -->|vector search\nproject_docs| DB
    BOT -->|reply via Graph API\n24h-window aware| META
    META -->|deliver| U

    subgraph Calling
        U2[Caller] -->|VoIP call| META
        META -->|call webhook + SDP| CALL[calling/]
        CALL --> SIP[Our SIP/WebRTC\nmedia endpoint]
        SIP -->|consent, then record| REC[Recorder]
        REC --> STT[Transcription]
        STT --> DB
    end

    Q -.->|domain events:\nmessage_received, call_completed,\nrecording_ready …| EXT[Future integrations\nCRM / Slack / analytics]
```

Related: [[ADR-001-stack]] · [[WhatsApp-Research-Report]] · [[Phase-0]]

#diagram #architecture #phase0
