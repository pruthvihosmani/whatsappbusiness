# ADR-001 — Tech Stack & Core Invariants

**Status:** Accepted · **Date:** 2026-07-07 · **Phase:** [[Phase-0]]

## Context
We need one stack for four capabilities (bot, archive, calling, monitoring)
that a small team can operate: relational archive + vector search + async
jobs, without running three datastores.

## Decision
- **Python 3.12 + FastAPI + uvicorn + httpx** — async-first web/API layer.
- **Postgres 16 + pgvector as the single datastore** — relational archive,
  event store, job queue, AND vector store. No Redis/ES/Pinecone in v1.
- **SQLAlchemy 2.x + Alembic** migrations.
- **LangChain + LangGraph** for the RAG bot; vault notes loaded by our own
  loader (`scripts/vault_loader.py`) — `langchain_community.ObsidianLoader`
  is deprecated, so we read markdown directly.
- **QueueBackend protocol** (enqueue/dequeue/ack/dead-letter):
  `PollingQueue` on Postgres (`FOR UPDATE SKIP LOCKED`) in v1; `RedisQueue`
  planned for Phase 5. Zero call-site changes on swap.
- **Domain events** through the queue are the plugin surface; `webhook_events`
  and `call_events` are append-only and replayable (`scripts/replay_events.py`).
- **API under `/api/v1`** from day one; breaking change ⇒ `/api/v2`.
- **`tenant_id` on every core table** (single default tenant today).
- **Secrets:** `.env` dev-only; production injects at runtime.
- **Quality gates:** ruff, mypy --strict, pytest (coverage ≥ 80% core paths).

## Consequences
- One datastore = simpler ops; Postgres queue polling adds latency vs Redis —
  acceptable at v1 volume, revisit in Phase 5.
- Replayability constrains schema changes: a migration that breaks
  `replay_events.py` is a wrong migration.
- Vector + relational in one DB means RAG reindex competes for the same
  instance — fine now, isolate later if needed.

Related: [[WhatsApp-Research-Report]] · [[system-overview]] · [[Home]]

#adr #architecture #phase0
