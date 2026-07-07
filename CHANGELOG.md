# Changelog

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
