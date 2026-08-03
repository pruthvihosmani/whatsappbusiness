# ADR-005 — Verification Document Lifecycle

**Status:** Accepted · **Date:** 2026-07-22 · **Phase:** [[Phase-3]]

## Context

The assigned flow asks the applicant for a degree certificate after confirming
their five details. AiSensy owns the conversation and temporary provider media;
this service owns durable workflow state, document metadata, audit history, and
the future university-verification handoff. Provider retries must not duplicate
a document or advance the workflow twice.

## Decision

1. Accept a provider media ID only while the server-owned request state is
   `awaiting_degree_certificate` and its optimistic version matches.
2. Download bytes through `AiSensyClient.get_media()` using the Project API
   password. Never treat the API Campaign Key as this credential.
3. Accept only PDF, JPEG, and PNG, up to 10 MiB. Verify the byte signature and
   reject an empty, truncated, unsupported, or MIME-spoofed response.
4. Store the bytes through the existing `Storage` protocol and persist only its
   opaque key plus MIME, size, SHA-256, provider media ID, and document ID.
   Never return the storage key from the API.
5. Deduplicate `(tenant, provider, media ID)` and retain immutable document
   revisions. An exact replay returns the original result
   without a second provider call, write, state change, or lifecycle event.
6. Commit document metadata, the request transition to
   `awaiting_identity_verification`, the outbox event, and the append-only audit
   event in one database transaction. Delete newly written bytes if that
   transaction cannot commit.

## Consequences

- A valid upload is durable and traceable without making local filesystem paths
  public.
- Provider retries are safe and cross-request media reuse is rejected.
- `LocalStorage` is a development implementation. Production requires an
  encrypted private object store, restricted service identity, backup policy,
  malware scanning/quarantine, and an approved applicant-document retention and
  erasure schedule.
- Clarification-driven replacement supersedes the current degree certificate
  while retaining its immutable revision and storage history.
- The public AiSensy schema still does not identify the media-ID field in a file
  webhook. A real signed upload payload remains the gate for automatic routing.

Links: [[verification-documents]] · [[ADR-004-aisensy-provider-boundary]] · [[Phase-3]]

#adr #phase3 #verification #documents #security
