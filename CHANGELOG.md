# Changelog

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
