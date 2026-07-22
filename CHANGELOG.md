# Changelog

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
