# Phase 0 — Project Bootstrap

**Status:** Done (pending human gate) · **Date:** 2026-07-07

## Goal
Stand up the full skeleton so Phase 1 (webhook ingestion + archive) starts on
rails: config, DB, queue, events, tests, CI, vault, RAG scripts.

## What was built
- `pyproject.toml` (hatchling; ruff/mypy-strict/pytest configured, markers
  `unit|integration|e2e`), `docker-compose.yml` (pgvector/pgvector:pg16 +
  healthcheck + initdb.sql enabling `vector`), `.env.example`, `.gitignore`,
  GitHub Actions CI (ruff + mypy + pytest).
- `core/` — pydantic-settings config (lru_cache singleton), lazy SQLAlchemy
  engine + `session_scope`, logging with correlation-id `ContextVar`.
- `app/main.py` — app factory, correlation-id middleware, Sentry init
  (no-op without DSN), `/healthz`.
- `app/events/` — `EventType` enum + `DomainEvent` model; `QueueBackend`
  protocol + `PollingQueue` (Postgres, `FOR UPDATE SKIP LOCKED`).
- `scripts/` — `vault_loader.py`, `reindex_docs.py`, `ask_docs.py`.
- Vault: [[Home]], [[WhatsApp-Research-Report]], [[ADR-001-stack]],
  [[system-overview]], Roadmap canvas.

## Gate result
- `ruff check .` ✅ · `mypy .` (strict) ✅ · `pytest` ✅ 6 passed
  (3 integration/e2e deselected — Docker was down; run
  `docker compose up -d && pytest -m integration`).

## Decisions
- [[ADR-001-stack]] — single Postgres datastore, QueueBackend protocol,
  replayable event store.
- `langchain_community` deprecated → own vault loader instead of
  ObsidianLoader.

## Gotchas
- `langchain-postgres` ships two PGVector APIs; we use `PGVector`
  with a psycopg3 connection string.
- mypy strict needs `scripts/__init__.py` or it double-maps module names.

## Next (Phase 1)
Webhook verification handshake, signature check, raw-first ingestion,
`wamid` dedup, archive schema (with `tenant_id`), replay script.

## HUMAN TASKS (gate to Phase 1)
- [ ] Create Meta app; add WhatsApp product (Business type app).
- [ ] Business verification in Business Manager.
- [ ] Register/confirm WABA phone number; note phone-number-id + WABA id.
- [ ] Generate system-user permanent token; fill `.env` from `.env.example`.
- [ ] Choose `WEBHOOK_VERIFY_TOKEN`; install ngrok for webhook dev tunnel.

Related: [[Home]] · [[ADR-001-stack]]

#phase0 #bootstrap #gates
