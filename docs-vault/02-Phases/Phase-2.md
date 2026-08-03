# Phase 2 — Degree Verification Workflow

**Status:** complete; document intake continues in [[Phase-3]] · **Date:** 2026-07-22

## Goal

Give the WhatsApp/AiSensy conversation layer a durable, auditable API for
starting a degree-verification request, capturing the five assigned fields,
reviewing them, and confirming that the workflow may request a degree
certificate.

## What was built

- `verification_requests` schema (migration `0003`) with tenant scoping,
  opaque public UUID, hashed idempotency keys, workflow state, optimistic
  version, applicant fields, timestamps, named constraints, and indexes.
- `verification_audit_events` is an append-only lifecycle history committed in
  the same transaction as the request and outbox job; queue acknowledgement
  cannot erase the audit trail.
- `POST /api/v1/verification-requests` creates an idempotent
  `collecting_details` draft. Reusing the key for another contact fails 409.
- `PATCH /api/v1/verification-requests/{request_id}/details` validates and
  atomically saves name, registration number, course, passing year, and college.
- `GET /api/v1/verification-requests/{request_id}` returns the safe review view.
- `POST .../{request_id}/confirm-details` advances complete drafts to
  `awaiting_degree_certificate`; repeated confirmation is an event-free no-op.
- Lifecycle events (`verification_request_created`,
  `verification_details_updated`, `verification_details_confirmed`) are staged
  in the transactional outbox with each workflow write and carry the originating
  request correlation ID.
- PII-bearing responses use `Cache-Control: no-store, private`; command payloads
  reject unknown fields, including any client-selected `state`.

The backend owns state. AiSensy supplies input and renders the returned state;
clients cannot set a state directly.

## Signed AiSensy adapter increment

- `/webhooks/aisensy` verifies the raw body against
  `X-AiSensy-Signature` and rejects missing configuration, bad signatures,
  or any mismatch between the configured, header, and signed payload project
  IDs.
- Authenticated deliveries are persisted raw and enqueued atomically before
  the `200` response.
- `aisensy_notifications` (migration `0004`) normalizes the documented
  envelope and deduplicates retries by tenant + notification ID.
- The worker emits `aisensy_user_message_received` exactly once for
  `message.sender.user`; the full message payload stays in Postgres instead of
  being copied into the queue.
- `AiSensyClient.get_media()` implements the official binary media endpoint
  and fails closed without a Project API password.
- Media-ID extraction is intentionally not implemented because AiSensy's
  public schema does not document the file-message `message_content` shape.
  One real signed media webhook is the acceptance gate.

Architecture and contract: [[ADR-004-aisensy-provider-boundary]] ·
[[aisensy-project-webhook-media]].

## Demonstration

```bash
curl -X POST http://localhost:8000/api/v1/verification-requests \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-verification-001' \
  -d '{"contact_wa_id":"15555550123"}'

curl -X PATCH http://localhost:8000/api/v1/verification-requests/REQUEST_ID/details \
  -H 'Content-Type: application/json' \
  -d '{"expected_version":1,"full_name":"Karthik R","registration_number":"12MB1234","course":"MBBS","passing_year":2022,"college_name":"ABC Medical College"}'

curl -X POST http://localhost:8000/api/v1/verification-requests/REQUEST_ID/confirm-details \
  -H 'Content-Type: application/json' \
  -d '{"expected_version":2}'
```

Replace `REQUEST_ID` with the UUID returned by the first call.

## Gate result

- `ruff check .` clean.
- `mypy .` strict clean across 73 source files.
- 52 unit/default tests and 57 PostgreSQL integration tests pass.
- Alembic `0001 -> 0002 -> 0003 -> 0004 -> 0003 -> 0004` smoke test passes in an
  isolated temporary PostgreSQL database.
- Verification and AiSensy models are registered in Alembic metadata. A full
  `alembic check` sees the new tables correctly; it still reports the pre-existing
  expression-index metadata drift for `ix_messages_body_fts`.
- One existing Starlette/httpx test-client deprecation warning remains.

## Explicit live boundary

This slice is a real local API and database workflow with an implemented
AiSensy signed-webhook boundary and Project API media client. It does **not**
claim a successful live AiSensy media transfer, DigiLocker, email, RGUHS, or
eLocker connection. No provider response is mocked as success. The next slice
begins by capturing the real file-message payload after account entitlement is
enabled.

The route currently follows the repository's one-default-tenant development
mode. It must not be internet-exposed until the local webhook secret and project
binding are configured and production ingress controls are in place.

## HUMAN TASKS

1. Rotate the AiSensy password exposed in the assignment screenshot.
2. Enable AiSensy PRO Project API + Project Webhook access, then configure the
   Project API password and webhook shared secret locally, not in chat.
3. Send one PDF and one JPEG/PNG through the inactive test flow so the exact
   signed media payload can be recorded and approved.
4. Decide whether the flow should collect `college_name` or the backend should
   add Gmail; the current UI and approved backend contract differ.
5. Obtain eLocker/RGUHS sandbox API documentation and credentials.
6. Start DigiLocker Requester onboarding before identity-verification work.
7. Approve the retention/erasure policy for applicant verification records;
   this is a compliance decision and is not guessed in code.
8. Set `OPENAI_API_KEY` only if vault RAG reindexing is required; reindex is
   pending because no key is configured locally.

Links: [[Phase-1]] · [[verification-requests]] · [[ADR-001-stack]]

#phase2 #verification #workflow #aisensy
