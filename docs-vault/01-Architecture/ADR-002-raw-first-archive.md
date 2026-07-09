# ADR-002 — Raw-First Archive & Transactional Outbox

## Context
Meta's Cloud API is **not a message store** and delivers webhooks
**at-least-once** with a hard expectation of `200 OK` in < 5 seconds
(slow/failing endpoints get throttled, then unsubscribed). We must never
lose a payload, never double-archive a message, and never block the
response on business logic. The engineering invariants (see
[[ADR-001-stack]]) also demand that the normalized archive be disposable —
rebuildable from an append-only event store at any time.

## Decision
1. **Raw-first ingestion.** `POST /webhooks/meta` (Meta callback URLs are
   infra-facing like `/healthz`, so unversioned — the `/api/v1` invariant
   covers OUR public API, not Meta's callback) validates
   `X-Hub-Signature-256` (HMAC-SHA256, fail closed — missing header, bad
   digest, or unset secret ⇒ 403, nothing stored), then commits the raw
   JSON to `webhook_events` **before** returning 200. No normalization in
   the request path.
2. **Transactional outbox.** The processing job (`webhook_received` event)
   is inserted in the *same transaction* as the raw row via
   `app.events.publish(session, event)`. A crash can never produce a
   stored event without its job, or a job without its event.
3. **Idempotent normalizer.** `app/archive/processor.py` is the only
   writer of the normalized tables. Contacts/conversations upsert
   (`ON CONFLICT DO UPDATE`), messages dedup on the globally-unique
   `wamid` (`ON CONFLICT DO NOTHING`), statuses dedup on
   `(wamid, status, timestamp)`. All conflict targets are **named
   constraints** — names live in both the models and migration 0001.
4. **Rank-gated delivery status.** `messages.delivery_status` only moves
   forward (`sent < delivered < read < failed`) via one atomic UPDATE, so
   out-of-order status webhooks can never regress `read` → `delivered`.
5. **Replay contract.** `scripts/replay_events.py --yes` wipes the
   normalized tables and re-processes every `webhook_events` row in
   arrival order with `emit_events=False` (rebuilds must not re-trigger
   bot replies or integrations). The raw store keeps duplicate deliveries;
   idempotency lives in the constraints, so replay converges.

## Consequences
- At-least-once delivery and full archive rebuilds are both safe by
  construction; the archive is provably disposable (tested end-to-end).
- ~~The event store grows monotonically — retention pruning is a
  Phase-2+ job~~ **superseded by [[ADR-003-data-lifecycle]]**: retention
  purges the raw store too (a policy sparing raw rows would be fiction —
  replay would resurrect everything); `messages.webhook_event_id` uses
  `ON DELETE SET NULL` so pruning raw history never breaks the archive.
- Schema evolution rule: any change to the normalized tables must keep
  `process_webhook_event` able to rebuild them from existing raw rows —
  a schema change that breaks replay is a wrong schema change.
- Gotcha: `create_all` (tests) and Alembic (prod) must agree on
  constraint names, since `ON CONFLICT` targets them by name. Named
  constraints in the models are therefore mandatory, not stylistic.

Links: [[Phase-1]] · [[webhooks-messages]] · [[webhook-flow]] · [[ADR-001-stack]]

#adr #phase1 #webhooks #archive #compliance
