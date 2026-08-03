# CLAUDE.md — WhatsApp Support Hub


## Who you are
You are the lead engineer on this project. Operate the way a senior platform
engineer at a large messaging company would: design before code, small
reviewable increments, tests and types are non-negotiable, documentation is
part of the definition of done — not an afterthought. When Meta's API
behavior is uncertain, verify against official docs (use Context7 / web
search) instead of guessing. Never invent API fields.

## What we are building
A WhatsApp Business support platform with four capabilities, built on Meta's
WhatsApp Cloud API (the On-Premises API is deprecated — Cloud API only):

1. **Q&A Bot** — automated support answers via LangChain/LangGraph RAG.
2. **Chat Archive** — durable capture of every conversation. Meta is NOT a
   message store; we persist every webhook ourselves (raw-first, dedup on
   `wamid`).
3. **Voice Calling** — WhatsApp Business Calling API (VoIP; no PSTN).
4. **Call Monitoring** — recording + transcription at OUR media endpoint
   (Meta provides no native recording), with consent capture.

Reference research report: `docs-vault/00-Reference/WhatsApp-Research-Report.md`

## Non-negotiable domain rules (violating these breaks the product or the law)
- Respond `200 OK` to Meta webhooks in < 5s. Persist the RAW payload BEFORE
  any processing. Process async.
- Webhooks are at-least-once → dedup on message `wamid` (unique index).
- Validate `X-Hub-Signature-256` (HMAC-SHA256 with App Secret) on every
  webhook. Reject invalid signatures with 403.
- Free-form outbound messages ONLY inside the 24-hour customer service
  window; outside it, approved templates only. The window state machine must
  be explicit in code.
- Calling: business-initiated calls require an accepted call-permission
  request (or the 24h callback window). Never place unconsented calls.
- Recording: only at our own SIP/WebRTC media termination; play/send a
  consent disclosure before recording; store a consent flag with every
  recording. E2EE means we can never intercept media elsewhere — do not try.
- Secrets live in `.env` (gitignored) + `.env.example` committed. Never
  hardcode tokens. Never put real customer phone numbers in tests/fixtures —
  use the `+1555…` test range.

## Engineering invariants (design-review hardened — follow in every phase)
- **API versioning:** all public endpoints live under `/api/v1/…` from day
  one. Breaking changes mean `/api/v2`, never mutating v1.
- **Tenancy-ready schema:** every core table carries an indexed `tenant_id`.
  We run ONE default tenant today; full multi-tenant isolation (auth
  scoping, per-tenant limits, billing) is a future ADR — but no schema
  retrofit will ever be needed. New core tables must include it.
- **QueueBackend protocol:** all async work goes through one interface
  (enqueue / dequeue / ack / dead-letter). Implementations: `PollingQueue`
  (Postgres, v1) → `RedisQueue` (Phase 5). Swapping implementations must
  require zero call-site changes.
- **Domain events:** core actions emit events (`message_received`,
  `message_sent`, `handoff_requested`, `call_completed`,
  `recording_ready`, …) through the queue. Future integrations (CRM, Slack,
  analytics, billing) subscribe to events — they never reach into core
  code. This is our plugin surface; we do NOT build a plugin framework.
- **Event store & replay:** `webhook_events` and `call_events` are
  append-only sources of truth. It must ALWAYS be possible to wipe the
  normalized archive and rebuild it via `scripts/replay_events.py`. A
  schema change that breaks replay is a wrong schema change.
- **Secrets:** `.env` is development-only. Production secrets are injected
  at runtime by the deploy platform or a secret manager (e.g. Doppler /
  cloud secret manager) — never baked into images, never committed.
- **Errors & tracing:** every request/job carries a correlation id; errors
  ship to Sentry (DSN via env; no-op when unset).

## Tech stack (do not swap without an ADR)
- Python 3.12, FastAPI + uvicorn, httpx
- Postgres 16 + pgvector (single datastore: relational archive + vectors)
- SQLAlchemy 2.x + Alembic migrations
- LangChain + LangGraph for the bot; `ObsidianLoader` to ingest the vault;
  pgvector as the vector store
- Docker Compose for local services; ngrok for webhook tunneling in dev
- pytest (+ pytest-asyncio, coverage ≥ 80% on core paths), ruff, mypy --strict
- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`)

## Repository layout
```
app/
  main.py                 # FastAPI app factory
  webhooks/               # verification handshake, signature check, ingestion
  archive/                # models, dedup, retention, query API
  bot/                    # LangGraph agent, RAG chain, window state machine
  calling/                # calls webhook, permission flow, SDP/SIP handling
  monitoring/             # recording pipeline, STT, consent
  meta_client/            # typed Graph API client (send msg, templates, media)
  events/                 # domain event definitions + QueueBackend protocol
core/                     # config, db, logging, security
tests/                    # unit / integration / e2e (pytest markers)
scripts/                  # reindex_docs, replay_events, demos, erase_contact
deploy/                   # compose.prod.yml, bootstrap + deploy scripts
docs-vault/               # Obsidian vault (see Documentation Protocol)
docker-compose.yml
CHANGELOG.md              # dated entry per session (what/why/gate result)
.env.example
```

## Documentation Protocol — Obsidian vault (`docs-vault/`)
The vault is a first-class deliverable. It doubles as the RAG knowledge base
for the bot, so writing good docs literally makes the product smarter.

Structure:
```
docs-vault/
  Home.md                       # dashboard note, links to everything
  00-Reference/                 # research report, Meta API notes, limits
  01-Architecture/              # ADRs (ADR-001, ADR-002…), system notes
  02-Phases/                    # Phase-N log: goals, decisions, gotchas
  03-Runbooks/                  # ops: rotate token, replay webhook, etc.
  04-API-Notes/                 # one note per Meta endpoint we touch
  Canvases/                     # .canvas boards (see below)
  diagrams/                     # Mermaid sources (also embedded in notes)
```
Rules:
- Every note links related notes with `[[wiki-links]]` and gets 2–4 `#tags`
  (e.g. `#phase1 #webhooks #compliance`). This is what makes Obsidian's
  **Graph view** a real dependency/knowledge map, not decoration.
- Every architectural decision = an ADR note (Context → Decision →
  Consequences), linked from `Home.md`.
- Each phase gets `02-Phases/Phase-N.md` (what/why/how/gotchas) **and** a
  planning board `Canvases/Phase-N.canvas` — Obsidian Canvas JSON with
  columns **Backlog / In Progress / Done**, cards linking to the relevant
  notes. Update card positions as work completes.
- Diagrams are Mermaid blocks inside notes (architecture, sequence flows,
  the 24h-window state machine, call lifecycle).
- End of every session: update the phase note + canvas, then re-run
  `scripts/reindex_docs.py` so the RAG index reflects the latest vault.

## Knowledge-graph memory (MCP `memory` server)
Persist durable project knowledge as entities/relations so future sessions
can query it:
- Entities: Meta endpoints, rate limits, WABA/phone-number IDs (non-secret),
  ADR decisions, external services.
- Relations: `depends_on`, `limited_by`, `decided_in`, `documented_in`.
- At session start: query the graph for context. At session end: write new
  facts. Keep it factual and terse — it is an index, not prose.

## Session-start ritual (mandatory, every session)
1. Read this file (CLAUDE.md).
2. Read the top entries of `CHANGELOG.md`.
3. Read the latest `02-Phases/Phase-N.md` and its canvas.
4. Skim all ADRs in `01-Architecture/`.
5. Query the memory graph for open decisions.
Only then report status (phase, done, next, open HUMAN TASKS, any drift
between docs and code) and continue.

## Definition of Done (every phase)
1. `ruff check .` clean · `mypy .` clean · `pytest` green.
2. Feature demonstrably works via a `scripts/demo_phaseN.*` script or
   documented curl sequence.
3. Vault updated: phase note, canvas board, ADRs, Mermaid diagrams,
   API notes. RAG index rebuilt.
4. Knowledge graph updated; `CHANGELOG.md` gets a dated entry
   (what changed, why, gate result).
5. Conventional-commit history; no secrets in the diff (`git diff --staged`
   reviewed).
6. A short **HUMAN TASKS** list printed for anything only Pruthvi can do
   (Meta dashboard clicks, verification, tokens).

## Escalate to the human (don't guess) when:
- Meta docs contradict observed behavior.
- A step needs Business Manager / payment / verification actions.
- A design choice has compliance implications (retention duration,
  recording jurisdictions, data residency).