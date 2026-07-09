#!/usr/bin/env bash
# Phase 1 demo: handshake → signed webhook → raw store → worker → archive → replay.
#
# Prereqs: `.venv` installed, local Postgres with the `whatsapp` role and
# `whatsapp_hub` DB (see docs-vault/02-Phases/Phase-1.md), no server on :8000.
set -euo pipefail
cd "$(dirname "$0")/.."

export WEBHOOK_VERIFY_TOKEN=demo-verify-token
export META_APP_SECRET=demo-app-secret
HOST=http://127.0.0.1:8000
BASE=$HOST/webhooks/meta   # Meta callback (infra-facing, unversioned)
API=$HOST/api/v1           # our public API

echo "--- 0. migrate"
.venv/bin/alembic upgrade head

.venv/bin/uvicorn app.main:app --port 8000 --log-level warning &
UVICORN_PID=$!
trap 'kill $UVICORN_PID 2>/dev/null' EXIT
sleep 2

echo "--- 1. Meta verification handshake (expects the challenge echoed)"
curl -sf "$BASE?hub.mode=subscribe&hub.verify_token=demo-verify-token&hub.challenge=424242"
echo

echo "--- 2. signed webhook POST (inbound text from +1555 test number)"
BODY='{"object":"whatsapp_business_account","entry":[{"id":"102290129340398","changes":[{"value":{"messaging_product":"whatsapp","metadata":{"display_phone_number":"15550029222","phone_number_id":"106540352242922"},"contacts":[{"profile":{"name":"Demo Customer"},"wa_id":"15550011111"}],"messages":[{"from":"15550011111","id":"wamid.DEMO-1","timestamp":"1751871600","text":{"body":"Hello from the Phase 1 demo"},"type":"text"}]},"field":"messages"}]}]}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$META_APP_SECRET" -hex | awk '{print $NF}')
curl -sf -X POST "$BASE" \
  -H "content-type: application/json" \
  -H "x-hub-signature-256: sha256=$SIG" \
  -d "$BODY"
echo

echo "--- 3. same POST unsigned is rejected (expect 403)"
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$BASE" \
  -H "content-type: application/json" -d "$BODY"

echo "--- 4. duplicate delivery (Meta retry) — accepted raw, deduped later"
curl -sf -X POST "$BASE" \
  -H "content-type: application/json" \
  -H "x-hub-signature-256: sha256=$SIG" \
  -d "$BODY"
echo

echo "--- 5. drain queue (worker --once)"
.venv/bin/python -m app.worker --once

echo "--- 6. archive: one message despite two deliveries"
psql -X -U whatsapp -d whatsapp_hub \
  -c "select wamid, direction, message_type, body from messages;" \
  -c "select count(*) as raw_events from webhook_events;"

echo "--- 7. archive read API: conversations (24h window state) + full-text search"
curl -sf "$API/conversations" | python -m json.tool
curl -sf "$API/search?q=demo" | python -m json.tool

echo "--- 8. retention dry-run (RETENTION_DAYS=365 → nothing to purge)"
.venv/bin/python -m scripts.run_retention --dry-run

echo "--- 9. wipe + replay from the event store"
.venv/bin/python -m scripts.replay_events --yes
psql -X -U whatsapp -d whatsapp_hub -c "select count(*) as messages_after_replay from messages;"

echo "--- demo complete"
