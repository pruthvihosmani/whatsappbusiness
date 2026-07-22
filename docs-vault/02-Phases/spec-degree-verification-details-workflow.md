---
title: 'Degree verification applicant-details workflow'
type: 'feature'
created: '2026-07-22'
status: 'done'
baseline_commit: 'b5df3f83f60d50ca2b25f5fe371201c494ee889a'
context:
  - '/Users/pruthvihosmani/Desktop/WhatsappBusiness/CLAUDE.md'
  - '/Users/pruthvihosmani/Desktop/WhatsappBusiness/docs-vault/02-Phases/Phase-1.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The repository archives WhatsApp traffic but has no durable application workflow for the assigned RGUHS degree-verification journey. AiSensy therefore has no authoritative API for starting a request, capturing the five applicant fields, reviewing them, or confirming that the workflow may advance.

**Approach:** Add the first production-shaped vertical slice: a persisted verification request with an explicit state machine and versioned FastAPI endpoints that AiSensy can call to create an idempotent draft, save validated applicant details, retrieve the review view, and confirm details before requesting a degree certificate.

## Boundaries & Constraints

**Always:** Keep PostgreSQL as the source of truth; include `tenant_id`; make create idempotent; validate registration number, course, passing year, college, and names at the API boundary; require complete details before confirmation; reject invalid state transitions; commit before returning success; expose no database identifiers belonging to a different tenant; emit auditable domain events for request creation, details update, and details confirmation.

**Ask First:** Any change that requires an undocumented AiSensy payload, live provider credentials, a DigiLocker/eLocker call, or a decision about supported course/college master data.

**Never:** Return fake provider success; store OTPs, Aadhaar numbers, passwords, or provider secrets; implement browser automation against eLocker; accept a client-selected workflow state; add document upload, identity verification, email OTP, payment, university submission, or university status transitions in this increment.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|---------------|----------------------------|----------------|
| Start draft | Contact WhatsApp ID plus `Idempotency-Key` | One `collecting_details` request; replay returns the same request | Missing/invalid key or contact returns 4xx |
| Save details | Draft plus all five valid fields | Persist normalized values and increment version | Invalid fields return 422 without partial persistence |
| Review | Existing request | Return only workflow-safe applicant fields and current state | Unknown request returns 404 |
| Confirm | Complete `collecting_details` request | Atomically advance to `awaiting_degree_certificate` | Missing fields or wrong state returns 409 |
| Duplicate confirmation | Already confirmed request | Return the unchanged confirmed resource | No duplicate event or transition |

</frozen-after-approval>

## Code Map

- `app/verification/models.py` -- request persistence, states, constraints, timestamps, and optimistic version.
- `app/verification/service.py` -- state transitions and idempotent domain operations independent of HTTP.
- `app/verification/router.py` -- AiSensy-callable `/api/v1/verification-requests` contract and Pydantic validation.
- `app/main.py` -- mounts the new router under the existing v1 API.
- `app/events/events.py` -- adds lifecycle event types for the verification workflow.
- `alembic/versions/0003_verification_requests.py` -- production schema matching SQLAlchemy metadata.
- `tests/unit/test_verification_service.py` -- transition rules and edge cases.
- `tests/integration/test_verification_api.py` -- real PostgreSQL API, idempotency, durability, and event assertions.
- `docs-vault/02-Phases/Phase-2.md` and `CHANGELOG.md` -- record delivered scope, gates, live-provider boundary, and next increment.

## Tasks & Acceptance

**Execution:**
- [x] `app/verification/` -- add the request model, service, schemas, and router so workflow rules have one owner.
- [x] `app/events/events.py` -- define creation, details-updated, and details-confirmed events for downstream adapters.
- [x] `alembic/versions/0003_verification_requests.py` -- add named constraints and tenant/idempotency indexes.
- [x] `app/main.py` -- expose the API within the established `/api/v1` boundary.
- [x] `tests/unit/test_verification_service.py` -- cover every state and validation edge in the I/O matrix.
- [x] `tests/integration/test_verification_api.py` -- prove persistence, idempotency, event atomicity, and HTTP errors against PostgreSQL.
- [x] `docs-vault/02-Phases/Phase-2.md`, `CHANGELOG.md` -- document what is live, what remains provider-gated, and exact checks run.

**Acceptance Criteria:**
- Given two identical start calls with one idempotency key, when both complete, then both return the same request and only one database row and creation event exist.
- Given valid complete details, when the applicant confirms them, then the state is durably `awaiting_degree_certificate` and a single confirmation event is committed atomically.
- Given incomplete details or a disallowed transition, when confirmation is requested, then the API returns 409 and leaves state and version unchanged.
- Given the new implementation, when project quality gates run, then Ruff, strict mypy, all unit tests, and all PostgreSQL integration tests pass.

## Spec Change Log

## Design Notes

The workflow state is server-owned. AiSensy supplies applicant inputs and renders returned state; it never tells the backend which state to enter. Provider-specific payload translation belongs in a later adapter once AiSensy's signed webhook contract is available.

## Verification

**Commands:**
- `.venv/bin/ruff check .` -- expected: clean.
- `.venv/bin/mypy .` -- expected: strict type check clean.
- `.venv/bin/pytest` -- expected: all non-integration tests pass.
- `.venv/bin/pytest -m integration` -- expected: all PostgreSQL integration tests pass.

Related: [[Phase-2]] · [[verification-requests]] · [[ADR-001-stack]]

#phase2 #verification #workflow #spec

## Suggested Review Order

**Workflow and API contract**

- Domain operations own idempotency, versioning, state transitions, and transactional writes.
  [`service.py:219`](../../app/verification/service.py#L219)

- Confirmation is an explicit, guarded, duplicate-safe transition.
  [`service.py:339`](../../app/verification/service.py#L339)

- Versioned routes expose the smallest provider-independent command surface.
  [`router.py:157`](../../app/verification/router.py#L157)

**Persistence and auditability**

- Request constraints keep state, confirmation, contact, and applicant details consistent.
  [`models.py:28`](../../app/verification/models.py#L28)

- Append-only events preserve lifecycle history after transient outbox acknowledgement.
  [`models.py:106`](../../app/verification/models.py#L106)

- Lifecycle history and outbox events commit atomically with request mutations.
  [`service.py:182`](../../app/verification/service.py#L182)

- Migration mirrors both models, constraints, foreign keys, and indexes.
  [`0003_verification_requests.py:20`](../../alembic/versions/0003_verification_requests.py#L20)

- Alembic registers verification metadata for safe future autogeneration.
  [`env.py:13`](../../alembic/env.py#L13)

**Validation, privacy, and failure behavior**

- Command schemas normalize valid data and forbid client-owned workflow fields.
  [`router.py:44`](../../app/verification/router.py#L44)

- Stable error codes and no-store headers support reliable provider adapters.
  [`router.py:127`](../../app/verification/router.py#L127)

- Domain validation protects non-HTTP callers from bypassing boundary rules.
  [`service.py:70`](../../app/verification/service.py#L70)

**Application wiring and tests**

- The workflow mounts under the established versioned API boundary.
  [`main.py:53`](../../app/main.py#L53)

- Concurrent PostgreSQL coverage proves one draft and one creation event.
  [`test_verification_api.py:58`](../../tests/integration/test_verification_api.py#L58)

- End-to-end coverage proves durable audit history and correlation propagation.
  [`test_verification_api.py:117`](../../tests/integration/test_verification_api.py#L117)

- Invalid inputs prove no partial write or lifecycle event leakage.
  [`test_verification_api.py:268`](../../tests/integration/test_verification_api.py#L268)

- Database tests enforce state/detail invariants below the service layer.
  [`test_verification_api.py:293`](../../tests/integration/test_verification_api.py#L293)

**Documentation**

- Phase notes distinguish the implemented API from gated live providers.
  [`Phase-2.md:12`](Phase-2.md#L12)

- API notes document idempotency, recovery, privacy, and authentication boundaries.
  [`verification-requests.md:6`](../04-API-Notes/verification-requests.md#L6)

- Changelog records scope, rationale, gates, and human-owned next steps.
  [`CHANGELOG.md:3`](../../CHANGELOG.md#L3)
