# Degree Verification Request API

Backend contract for the deterministic applicant-details portion of the
WhatsApp workflow. All routes are under `/api/v1/verification-requests`.

## Contract

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/verification-requests` | Create/replay a draft using `Idempotency-Key` |
| `PATCH` | `/verification-requests/{request_id}/details` | Save all five fields at `expected_version` |
| `GET` | `/verification-requests/{request_id}` | Read the workflow-safe review view |
| `POST` | `/verification-requests/{request_id}/confirm-details` | Confirm complete details |

Create returns 201 for a new row and 200 for an idempotent replay. The
`Idempotency-Key` must be 16–128 allowed ASCII characters; use a freshly
generated UUID or equivalent high-entropy value. Validation
failures return 422; unknown/other-tenant resources return 404; idempotency,
version, incomplete-details, and state conflicts return 409.

`request_id` is an opaque UUID. Raw idempotency keys, internal database IDs,
and `tenant_id` are never returned. Every timestamp is serialized in UTC.
PII-bearing responses include `Cache-Control: no-store, private`. Conflict
responses have a stable `detail.code`; version conflicts also return
`expected_version` and `current_version`.

If a client loses the response to a details update, it should `GET` the request
and compare the normalized fields and current version before retrying. Details
updates intentionally use optimistic concurrency; only draft creation and
duplicate confirmation are idempotent in this slice.

## State

```mermaid
stateDiagram-v2
    [*] --> collecting_details: create
    collecting_details --> collecting_details: save valid details
    collecting_details --> awaiting_degree_certificate: confirm complete details
```

The state field is output-only. Provider adapters must map provider payloads
to these commands; they must never choose a destination state.

These routes currently inherit the repository's single default-tenant
development mode. A signed AiSensy adapter or authenticated tenant-principal
dependency is required before public exposure.

Related: [[Phase-2]] · [[ADR-001-stack]]

#api #verification #workflow #phase2
