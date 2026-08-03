# Phase 3 — Degree Certificate Intake

**Status:** complete; identity continues in [[Phase-4]] · **Date:** 2026-07-22

## Goal

Implement the next ordered step in the assigned PDF: after applicant details
are confirmed, fetch one degree certificate from AiSensy, validate and retain
it safely, audit the operation, and advance to identity verification.

## Delivered

- Migration `0005` adds `verification_documents` and extends the request/audit
  constraints with `awaiting_identity_verification` and
  `verification_document_attached`.
- `POST /api/v1/verification-requests/{request_id}/documents/degree-certificate`
  accepts an AiSensy media ID plus `expected_version`.
- The endpoint calls the official Project API media client, accepts a nonempty
  PDF/JPEG/PNG up to 10 MiB, verifies its magic bytes and declared MIME, hashes
  it, and saves it behind the `Storage` protocol.
- The response exposes safe metadata and the new workflow version, not the
  internal storage key.
- Exact provider retries return 200 without downloading, storing, emitting, or
  transitioning again. Reusing the same media for another request fails 409.
- A wrong state fails before provider I/O. Invalid bytes leave the request,
  document table, outbox, audit history, and storage unchanged.
- A successful attachment advances version 3 to version 4 and moves
  `awaiting_degree_certificate` to `awaiting_identity_verification`.

```mermaid
stateDiagram-v2
    collecting_details --> awaiting_degree_certificate: confirm details
    awaiting_degree_certificate --> awaiting_identity_verification: valid degree certificate
```

Contract and decision: [[verification-documents]] ·
[[ADR-005-verification-document-lifecycle]].

## Live boundary

The code targets AiSensy's production Project API and does not substitute a
dummy success. Automated webhook-to-request routing is still disabled because
the official public Message schema does not document where the media ID and
workflow request correlation appear for an inbound file. A real signed PDF and
image notification must establish that mapping.

DigiLocker, Aadhaar OTP, Gmail verification, payment proof, RGUHS/eLocker
submission, status tracking, and clarification replacement remain later SDLC
increments. OTP and Aadhaar values must never be stored by this service.

## Gate result

- `ruff check .` clean and strict `mypy .` clean across 75 source files.
- 53 default/unit tests and 66 real-PostgreSQL integration tests pass.
- Nine focused document tests cover successful PDF/JPEG/PNG ingestion,
  octet-stream detection, transactional event metadata, exact replay, invalid
  state, MIME spoofing, cross-request reuse, and missing-credential failure.
- Alembic `0001 -> 0005 -> 0004 -> 0005` passes in an isolated database.
  `alembic check` reports only the repository's pre-existing
  `ix_messages_body_fts` expression-index metadata drift.
- The remaining warning is the existing Starlette/httpx test-client
  deprecation; it does not affect the runtime provider client.

## HUMAN TASKS

1. Rotate credentials visible in assignment screenshots before any live use.
2. Enable AiSensy PRO Project API + Project Webhook and configure
   `AISENSY_PROJECT_ID`, `AISENSY_PROJECT_API_PASSWORD`, and
   `AISENSY_WEBHOOK_SECRET` locally or in a secret manager—not in chat.
3. Send a PDF and JPEG/PNG through the test flow and provide the signed webhook
   payload with secrets and personal content redacted.
4. Correct the AiSensy flow ordering/fields to match the approved PDF: collect
   college name, then degree certificate, then DigiLocker. The screenshot flow
   currently captures Gmail earlier and combines uploads.
5. Approve encrypted object storage, malware scanning/quarantine, applicant
   document retention/erasure, and backup access before production documents.
6. Complete DigiLocker Requester onboarding for the next phase.

Links: [[Phase-2]] · [[aisensy-project-webhook-media]] · [[verification-requests]]

#phase3 #verification #documents #aisensy
