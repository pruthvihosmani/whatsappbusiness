# Phase 2 — Degree Verification Workflow

**Status:** applicant-details increment done; provider/RAG gates pending · **Date:** 2026-07-22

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
- `mypy .` strict clean across 63 source files.
- 44 unit/default tests and 51 PostgreSQL integration tests pass.
- Alembic `0001 -> 0002 -> 0003 -> 0002 -> 0003` smoke test passes in an
  isolated temporary PostgreSQL database.
- Verification models are registered in Alembic metadata. A full `alembic check`
  now sees the verification tables correctly; it still reports the pre-existing
  expression-index metadata drift for `ix_messages_body_fts`.
- One existing Starlette/httpx test-client deprecation warning remains.

## Explicit live boundary

This slice is a real local API and database workflow. It does **not** claim
live AiSensy, DigiLocker, email, RGUHS, or eLocker connectivity. No provider
response is mocked as success. The next slice begins with the degree-certificate
media handoff after the signed AiSensy webhook/API contract is available.

The route currently follows the repository's one-default-tenant development
mode. It must not be internet-exposed until a signed AiSensy adapter or another
authenticated tenant principal is added.

## HUMAN TASKS

1. Rotate the AiSensy password exposed in the assignment screenshot.
2. Provide AiSensy Project API access and the signed inbound webhook contract
   through local environment configuration, not chat.
3. Obtain eLocker/RGUHS sandbox API documentation and credentials.
4. Start DigiLocker Requester onboarding before identity-verification work.
5. Approve the retention/erasure policy for applicant verification records;
   this is a compliance decision and is not guessed in code.
6. Set `OPENAI_API_KEY` only if vault RAG reindexing is required; reindex is
   pending because no key is configured locally.

Links: [[Phase-1]] · [[verification-requests]] · [[ADR-001-stack]]

#phase2 #verification #workflow #aisensy
