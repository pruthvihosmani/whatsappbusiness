# ADR-004 — AiSensy Conversation and Provider Boundary

**Status:** Accepted · **Date:** 2026-07-22 · **Phase:** [[Phase-2]]

## Context

The applicant conversation already exists in AiSensy Flow Builder. AiSensy
collects contact attributes and document messages, while this repository owns
the durable verification state machine, audit history, media storage, and
future provider calls. AiSensy's documented webhook envelope and signature are
available, but its published `message_content` schema does not describe the
media-ID shape for `IMAGE`, `VIDEO`, `FILE`, or `AUDIO` messages.

## Decision

1. Keep the AiSensy flow as the conversation UI; do not recreate it in the
   FastAPI application.
2. Receive AiSensy notifications at `/webhooks/aisensy`, independently of the
   Meta callback. Validate `X-AiSensy-Signature` over the exact raw body and
   require the header, payload, and configured project IDs to match.
3. Persist every authenticated delivery in the existing raw webhook store,
   then asynchronously normalize it into `aisensy_notifications`, deduplicated
   by `(tenant_id, notification_id)`.
4. Emit `aisensy_user_message_received` only for the first accepted delivery
   of `message.sender.user`. Subscribers load the normalized record by ID; the
   queue does not copy the full PII-bearing payload.
5. Put Project API transport behind `AiSensyClient`. `get_media(project_id,
   media_id)` sends the documented Project API request and returns binary
   content. It fails closed when the Project API password is absent.
6. Do not infer a media ID from undocumented fields. Capture and approve one
   real file-message webhook before adding the document-to-verification mapping.

## Consequences

- AiSensy retries and out-of-order delivery cannot duplicate downstream work.
- Normalized notification content is deleted with its retained raw delivery;
  the existing chat retention cutoff cannot leave an orphaned PII copy.
- Provider payload changes remain isolated from the verification domain.
- The current increment is executable locally, but live document ingestion is
  gated by the PRO Project API/webhook entitlement and a recorded real payload.
- The existing AiSensy Flow Builder fields currently differ from the backend
  details contract: the flow captures Gmail, while the backend requires
  `college_name`. That mapping is a product decision, not silently guessed.

Links: [[aisensy-project-webhook-media]] · [[verification-requests]] · [[ADR-002-raw-first-archive]]

#adr #phase2 #aisensy #webhooks
