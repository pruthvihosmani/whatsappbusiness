# Phase 1 — Webhook Ingestion + Chat Archive

**Status:** code complete, gates green (2026-07-08). Live traffic still
gated on the Meta credentials (HUMAN TASKS from [[Phase-0]]).

## Goal
Durable capture of every WhatsApp conversation: verified webhook endpoint,
raw-first persistence, async normalization into a replayable archive.

## What was built
- **Endpoints** (`app/webhooks/`): GET handshake (verify token, echo
  challenge) + POST ingestion (signature check → raw insert → outbox job →
  200). Signature logic isolated in `security.py` (pure, unit-tested).
- **Schema** (Alembic migration `0001`, models in `app/archive/models.py`):
  `webhook_events` (append-only raw store), `contacts`, `conversations`
  (carries `last_customer_message_at` — the Phase-2 24h-window anchor),
  `messages` (unique `wamid`), `message_statuses` (append-only history),
  `event_queue` (PollingQueue). Every table has indexed `tenant_id`.
- **Normalizer** (`app/archive/processor.py`): idempotent, single-writer,
  emits `message_received` domain events; `emit_events=False` for replay.
- **Worker** (`python -m app.worker [--once]`): drains the queue, retries
  via visibility lease, marks failed raw events for operators.
- **Replay** (`python -m scripts.replay_events --yes`): wipe + rebuild the
  archive from raw events — the event-store invariant, proven by test.
- **Events**: new `EventType.WEBHOOK_RECEIVED`; `publish(session, event)`
  transactional-outbox helper (PollingQueue.enqueue now delegates to it).

## Decisions (details in [[ADR-002-raw-first-archive]])
raw-first commit before 200 · transactional outbox · named-constraint
upserts · rank-gated delivery status · replay never re-emits events ·
invalid signatures stored nowhere (fail closed, no DoS surface).

## Gotchas
- FastAPI yield-dependency teardown runs **after** the response is sent —
  committing there would 200-before-durable. Endpoints commit explicitly;
  `core.db.get_db` deliberately never commits.
- `ON CONFLICT (constraint=…)` needs the **same constraint names** from
  `create_all` (tests) and Alembic (prod) → constraints are named in the
  models, `unique=True` shorthand is banned on dedup keys.
- No Docker on this machine → integration tests + demo run against
  Homebrew Postgres 16 (`whatsapp` role, `whatsapp_hub[_test]` DBs);
  `tests/integration/conftest.py` skips cleanly when Postgres is down.
- Status webhooks can arrive before we ever stored the outbound message
  (Phase-2 sends) → `message_statuses.wamid` is indexed but NOT an FK.

## Gate result (2026-07-08)
`ruff check .` clean · `mypy .` strict clean (42 files) ·
`pytest` 26 unit + 17 integration all green · coverage 82 % overall
(router 92 %, security/processor/events 100 %).

## Demo
`scripts/demo_phase1.sh` — handshake, signed POST, 403 for unsigned,
duplicate delivery deduped, worker drain, psql inspection, full replay.

## HUMAN TASKS (unchanged from Phase-0, still open)
1. Create the Meta app + enable WhatsApp product.
2. Business verification in Business Manager.
3. Register the WABA phone number; note `phone_number_id` + `WABA_ID`.
4. Generate a system-user token; fill `.env` (copy `.env.example`).
5. Choose `WEBHOOK_VERIFY_TOKEN`; install ngrok; subscribe the webhook
   (callback URL + verify token in App Dashboard → WhatsApp → Configuration).
6. Optional for RAG: set `OPENAI_API_KEY` and run `scripts/reindex_docs.py`.

Links: [[Phase-0]] · [[ADR-002-raw-first-archive]] · [[webhooks-messages]] · [[webhook-flow]] · [[Home]]

#phase1 #webhooks #archive #compliance
