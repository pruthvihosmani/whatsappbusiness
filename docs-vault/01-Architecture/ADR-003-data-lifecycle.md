# ADR-003 — Data Lifecycle: Media Archival & Retention

**Status:** Accepted · **Date:** 2026-07-09 · **Phase:** [[Phase-1]]

## Context
Two Phase-1 spec gaps interlock:
1. **Media.** Meta's media messages carry only a `media_id`; the download
   URL (`GET /{media_id}` → lookaside URL) **expires within minutes**.
   E2EE means there is no second chance — if we don't fetch at ingest
   time, the attachment is gone forever. Replay (ADR-002) cannot
   re-download.
2. **Retention.** ADR-002 left the raw `webhook_events` store growing
   monotonically. But raw rows contain full message content, so any
   compliance retention policy that purged only the normalized archive
   would be fiction: replay would resurrect everything.

## Decision
1. **Eager media download in the normalizer.** `process_webhook_event`
   downloads media inline (Graph `GET /{media_id}` → lookaside fetch) and
   records the outcome in `media_assets` (unique `wamid`; status
   `pending|stored|failed`). A media failure never fails the event — the
   message row still lands, the asset row records the error.
2. **Storage protocol.** Files go through `app/archive/storage.py`
   (`save/load/exists/delete`), keyed `{tenant_id}/{media_id}{ext}`.
   `LocalStorage` (under `MEDIA_DIR`) in v1; an S3 backend swaps in with
   zero call-site changes — `storage_path` stores the backend-agnostic
   KEY, not a filesystem path.
3. **Replay preserves download outcomes.** `replay_events.py` passes
   `download_media=False` and does NOT wipe `media_assets`: a download
   outcome is external state that cannot be rebuilt from the event store.
   Asset rows survive via `ON CONFLICT DO NOTHING`; on a fresh restore
   they are recreated as `pending` for operators to reconcile.
4. **Retention purges the raw store too.** `run_retention` (cron:
   `scripts/run_retention.py [--dry-run]`) deletes, older than
   `RETENTION_DAYS`: messages, statuses, media assets **and their files**,
   and the raw `webhook_events` rows. After a purge, replay rebuilds
   exactly the retained window. Every run writes a `retention_runs` audit
   row (compliance evidence), even when nothing was purged.
5. **Threads outlive content.** Contacts/conversations are kept — thread
   metadata without bodies is not retained content. Person-level GDPR
   erasure is a separate flow (`scripts/erase_contact.py`, future phase).

## Consequences
- ADR-002's "event store grows monotonically" consequence is superseded:
  the raw store is append-only *between retention runs*, and replay
  guarantees now hold for the retained window, not all history.
- Media bytes live outside Postgres; DB backups alone no longer capture
  everything — `MEDIA_DIR` (or the future bucket) must be backed up too.
- Files are deleted before commit in a purge; a crashed run may re-delete
  already-missing files (idempotent), never the reverse — rows without
  files beat files without rows.
- `RETENTION_DAYS` (default 365) is a compliance lever — changing it per
  jurisdiction is a HUMAN decision, not an engineering default.

Links: [[ADR-002-raw-first-archive]] · [[Phase-1]] · [[messages-send-media]] · [[Home]]

#adr #phase1 #media #retention #compliance
