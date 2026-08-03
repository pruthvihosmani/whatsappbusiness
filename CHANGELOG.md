# Changelog

## 2026-08-03 — Live Meta webhook and interactive welcome menu

**What:** Connected the Meta test WABA to the signed `/webhooks/meta`
callback through a temporary HTTPS tunnel, confirmed a real inbound message,
and added a queue-driven RGUHS welcome menu. The worker now answers the first
inbound text or an explicit greeting/menu request with an official Cloud API
interactive reply-button message for Degree Verification, Track Status, and
Contact Support. Interactive sends use the existing 24-hour-window gate,
archive as outbound messages, and receive normal sent/delivered status events.
The feature is disabled by default and enabled explicitly with
`BOT_AUTOREPLY_ENABLED=true` after live Meta configuration.

**Why:** The direct Meta demo previously stopped after signed ingestion and
archival. A real automated response is required to reproduce the opening step
of the assigned degree-verification journey without AiSensy.

**Gate result:** Meta Graph API v25.0 returned 200 for the live interactive
send and its status advanced from sent to delivered. `ruff check .` and strict
`mypy .` pass; 63 default/unit and 70 real-PostgreSQL integration tests pass.
The existing Starlette/httpx TestClient deprecation warning remains.

## 2026-07-22 — Complete degree-verification SDLC workflow

**What:** Completed Phases 4–7 after document intake. Added a configurable
DigiLocker Requester OAuth 2.0/OpenID client with authorization code + PKCE,
single-use hashed state sessions, token discard, and hashed identity subject.
Added SMTP/TLS email ownership challenges with HMAC-only code storage, ten-minute
expiry, and five-attempt lockout. Added validated AiSensy payment-proof intake,
explicit final confirmation, unique applicant references, safe status tracking,
authenticated legal status transitions, and clarification-driven immutable
degree-certificate revisions. Migration `0006` adds the supporting fields,
constraints, identity/email/status tables, document revisions, and rollback.
Also represented the existing message FTS expression index in model metadata,
removing the historical Alembic drift. Added epics, sprint status, ADR-006,
Phases 4–7, lifecycle API notes, and a full workflow canvas.

**Why:** The assigned PDF continues from degree upload through DigiLocker,
email confirmation, payment proof, submission, tracking, clarification, and
successful verification. Each step now has an explicit server-owned state,
optimistic version, transaction, audit record, outbox event, controlled provider
failure, and test rather than relying on AiSensy attributes or dummy success.

**Gate result:** `ruff check .` clean · strict `mypy .` clean across 87 source
files · 59 default/unit and 69 real-PostgreSQL integration tests green. Alembic
`0001 -> 0006 -> 0005 -> 0006` passes in an isolated database and `alembic
check` reports no new operations. Sprint tracking validates as YAML with four
epics and eleven stories done. The only remaining automated-test warning is the
existing Starlette/httpx TestClient deprecation.

**Live gates:** DigiLocker Requester approval and partner-issued configuration;
SMTP account/domain configuration; a real signed AiSensy PDF/image webhook to
approve media-ID/request correlation; an official RGUHS/eLocker API contract or
approved human-operator process; tenant authentication/workforce SSO; encrypted
private object storage with malware quarantine; callback access-log redaction;
and approved applicant data retention/erasure. No Aadhaar, DigiLocker OTP,
OAuth token, or raw email code is persisted.

## 2026-07-22 — Degree-certificate intake and guarded workflow transition

**What:** Added Phase 3's real AiSensy media-to-verification command. Migration
`0005` introduces tenant-scoped `verification_documents`, extends the request
state machine to `awaiting_identity_verification`, and admits the append-only
`verification_document_attached` audit event. The new
`POST /api/v1/verification-requests/{request_id}/documents/degree-certificate`
route downloads an explicit media ID through the production AiSensy Project API
client, accepts only nonempty PDF/JPEG/PNG up to 10 MiB, validates declared MIME
against magic bytes, stores the content behind `Storage`, persists SHA-256 and
safe metadata, and atomically advances the request. Exact retries are
event-free and do not redownload; cross-request media reuse, stale versions,
wrong states, invalid content, and missing credentials fail closed. Internal
storage keys are never returned, and newly written bytes are removed if the
database transaction cannot commit. Added ADR-005, the Phase-3 API/phase notes,
and the Phase-3 canvas.

**Why:** The assigned PDF places degree-certificate upload immediately after
details confirmation. This increment makes that step durable, auditable, and
retry-safe without pretending the undocumented inbound AiSensy file payload or
future DigiLocker/RGUHS providers already work.

**Gate result:** `ruff check .` clean · strict `mypy .` clean across 75 source
files · 53 default/unit and 66 PostgreSQL integration tests green. Alembic
`0001 -> 0005 -> 0004 -> 0005` passed in an isolated database. `alembic check`
still reports only the pre-existing `ix_messages_body_fts` expression-index
metadata drift. The existing Starlette/httpx test-client warning remains.

**Human gate:** enable AiSensy PRO Project API/webhook access, configure secrets
outside chat, capture one real signed PDF and image webhook to approve media-ID
and request correlation, correct the Flow Builder college/Gmail and upload-order
drift, and approve encrypted object storage, malware quarantine, access audit,
backup, and applicant-document retention/erasure before production traffic.

## 2026-07-22 — Signed AiSensy webhook and media boundary

**What:** Added a provider-isolated AiSensy integration around the existing
Flow Builder journey. `POST /webhooks/aisensy` now validates the official raw
body HMAC (`X-AiSensy-Signature`), binds both the header and signed payload to
the configured project, persists every authenticated delivery raw, and stages
processing through the transactional queue. Migration `0004` adds
tenant-scoped `aisensy_notifications`, deduplicated by notification ID; the
worker emits one `aisensy_user_message_received` event for the first
`message.sender.user` delivery. Normalized PII is cascade-deleted with its raw
event by the existing retention purge. `AiSensyClient.get_media()` implements
the official binary Get Media By ID request and fails closed without a Project
API password. Added environment documentation, ADR-004, provider API notes,
an official-shape fixture, and security/client/PostgreSQL integration tests.

**Why:** The AiSensy conversation is already built; this repository needs a
secure, retry-safe adapter to make it an auditable backend workflow. The
published schema does not document the media-ID location for file messages, so
the implementation stops at an explicit media-ID client instead of inventing
a payload field or claiming dummy provider success.

**Gate result:** `ruff check .` clean · `mypy .` strict clean (73 files) · 52
default/unit tests and 57 PostgreSQL integration tests green. Alembic
`0001 -> 0004 -> 0003 -> 0004` passed in an isolated database. `alembic check`
still reports only the pre-existing `ix_messages_body_fts` expression-index
metadata drift. The existing Starlette/httpx deprecation warning remains.

**Human gate:** enable AiSensy PRO Project API + Project Webhook, configure the
Project API password and shared secret locally, send one PDF and one JPEG/PNG
through the inactive flow, and decide the attribute drift (`gmail_id` in the
flow versus `college_name` in the approved backend contract). Rotate the
credentials exposed in screenshots before live traffic.

## 2026-07-22 — Degree-verification applicant-details workflow

**What:** Added the first assigned RGUHS verification vertical slice. Migration
`0003` introduces tenant-scoped `verification_requests` with opaque UUIDs,
hashed idempotency keys, explicit workflow state, optimistic versions, five
applicant fields, named constraints, and indexes, plus an append-only
`verification_audit_events` history. New `/api/v1/verification-requests`
routes create/replay drafts, save validated details, return a review view, and
idempotently confirm complete details into `awaiting_degree_certificate`.
Every mutation emits a verification lifecycle event through the transactional
outbox and atomically stores its audit record and request correlation ID.
Provider state remains server-owned; unknown command fields are rejected, and
no AiSensy, DigiLocker, or eLocker success is simulated.

**Why:** AiSensy needs a durable business-workflow API, not conversation
attributes as the system of record. This establishes the audited state machine
before adding sensitive documents and identity-provider integrations.

**Gate result:** `ruff check .` clean · `mypy .` strict clean (63 files) ·
44 unit/default + 51 PostgreSQL integration tests green · Alembic upgrade,
downgrade, and re-upgrade pass in an isolated database. Existing Starlette/httpx
test-client deprecation warning remains.

**Human gate:** rotate the password shown in the assignment screenshot; provide
AiSensy Project API/signed-webhook documentation, eLocker/RGUHS sandbox API
contract, DigiLocker Requester onboarding details, and an approved applicant
record retention/erasure policy. RAG reindex remains pending because
`OPENAI_API_KEY` is not configured.

## 2026-07-09 — Session 2: Phase-1 spec alignment (window, media, retention, read API, MetaClient)

**What:** Closed the spec gaps on top of the Phase-1 pipeline (migration
`0002`). 24h-window state machine (`app/archive/window.py`;
`conversations.window_expires_at` replaces `last_customer_message_at`,
backfilled +24h; emits `window_opened`, statuses emit `status_changed`).
Eager media archival in the normalizer (`media_assets` table, Storage
protocol with `LocalStorage` under `MEDIA_DIR`, key
`{tenant}/{media_id}{ext}`; failures never fail the event). Retention
purge (`run_retention` + cron CLI `scripts/run_retention.py --dry-run`)
deletes messages/statuses/media **and raw events** past `RETENTION_DAYS`,
writing `retention_runs` audit rows — ADR-003. Replay updated: preserves
media outcomes (external state), passes `download_media=False`. Archive
read API under `/api/v1`: conversations (live window state), messages,
Postgres FTS `/search` (GIN expression index). Typed `MetaClient` (Graph
v23.0): `send_text` fails closed outside the window, `send_template`
always legal, sends archived as outbound + `message_sent`. Meta callback
renamed to `/webhooks/meta` (infra-facing, unversioned; `/api/v1` is for
OUR API); `webhook_events.signature_ok` recorded. Tests rebuilt on
recorded JSON fixtures + `tests/payloads.py` builders; integration
conftest now `drop_all`+`create_all` so the test schema tracks models.

**Why:** The window rule is the compliance core every send must pass;
media URLs die in minutes so ingest-time download is the only archival
option; a retention policy that spared raw events would be fiction
(replay would resurrect everything).

**Gate result:** `ruff check .` clean · `mypy .` strict clean (47 files) ·
`pytest` 32 unit + 35 integration green · coverage 85% ·
`scripts/demo_phase1.sh` end-to-end pass (handshake → signed ingest →
dedup → worker → archive API + FTS → retention dry-run → replay).

**Human gate:** unchanged (Meta app, verification, number, tokens, ngrok
subscribe — callback now `/webhooks/meta`); RAG reindex still pending
`OPENAI_API_KEY`.

## 2026-07-08 — Session 1: Webhook ingestion + chat archive (Phase 1)

**What:** Full ingest pipeline. `app/webhooks/` (GET verify handshake;
POST with X-Hub-Signature-256 HMAC check — fail closed, 403 stores
nothing; raw payload + `webhook_received` job committed in ONE tx via new
`app.events.publish` transactional outbox, then 200). Alembic wired
(`0001`: `webhook_events`, `contacts`, `conversations`, `messages` unique
`wamid`, `message_statuses`, `event_queue` — all with indexed
`tenant_id`). `app/archive/processor.py` idempotent normalizer
(named-constraint upserts, rank-gated delivery status, emits
`message_received`; `emit_events=False` for replay).
`python -m app.worker [--once]` queue drain with lease-based retry.
`scripts/replay_events.py --yes` wipes + rebuilds the archive from raw
events (proven by test). `scripts/demo_phase1.sh` end-to-end demo.
New `EventType.WEBHOOK_RECEIVED`; `core.db.get_db` FastAPI dependency
(no commit on teardown — endpoints commit at the durability point).

**Why:** Archive is the product's memory; raw-first + replay is the
event-store invariant every later phase builds on (bot window state,
billing analytics, integrations).

**Gate result:** `ruff check .` clean · `mypy .` strict clean (42 files) ·
`pytest` 26 unit + 17 integration green (local Homebrew Postgres 16 —
Docker absent on this machine; `whatsapp_hub[_test]` DBs created) ·
coverage 82%. ADR-002 + Phase-1 note/canvas + API note + Mermaid flow in
vault. RAG reindex still pending `OPENAI_API_KEY`.

**Human gate to live traffic:** unchanged Phase-0 list (Meta app,
verification, number, token, verify token, ngrok + subscribe).

## 2026-07-07 — Session 0: Project bootstrap (Phase 0)

**What:** Full skeleton. `pyproject.toml` (ruff/mypy-strict/pytest),
`docker-compose.yml` (pgvector/pgvector:pg16 + initdb enabling `vector`),
`.env.example`, CI workflow. `core/` (settings, lazy engine +
`session_scope`, correlation-id logging). `app/main.py` (factory,
correlation middleware, Sentry no-op init, `/healthz`). `app/events/`
(`DomainEvent`, `EventType`, `QueueBackend` protocol, Postgres
`PollingQueue` with `FOR UPDATE SKIP LOCKED`). `scripts/` RAG tooling
(`vault_loader.py`, `reindex_docs.py`, `ask_docs.py` — own loader;
`langchain_community.ObsidianLoader` deprecated). Vault seeded: Home,
research reference, ADR-001, Phase-0 note, Roadmap canvas, system-overview
Mermaid diagram.

**Why:** Phase 1 (webhooks + archive) needs config/DB/queue/events/test
rails in place; vault doubles as the bot's RAG corpus.

**Gate result:** `ruff check .` clean · `mypy .` (strict, 26 files) clean ·
`pytest` 6 passed (integration/e2e deselected — Docker down; RAG index not
built — needs `OPENAI_API_KEY` + Postgres).

**Human gate to Phase 1:** Meta app + business verification + phone number
+ tokens → `.env` (see `docs-vault/02-Phases/Phase-0.md`).
