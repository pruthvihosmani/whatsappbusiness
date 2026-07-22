# WhatsApp Support Hub — Home

Dashboard for the project vault. This vault doubles as the RAG knowledge
base for the Q&A bot — good docs literally make the product smarter.

## What we're building
Four capabilities on Meta's WhatsApp **Cloud API** (On-Premises is deprecated):
1. **Q&A Bot** — LangChain/LangGraph RAG over this vault.
2. **Chat Archive** — durable capture of every conversation (Meta is not a message store).
3. **Voice Calling** — WhatsApp Business Calling API (VoIP, no PSTN).
4. **Call Monitoring** — recording + transcription at our media endpoint, with consent.

## Navigation
- Reference: [[WhatsApp-Research-Report]]
- Architecture: [[ADR-001-stack]] · [[ADR-002-raw-first-archive]] · [[ADR-003-data-lifecycle]] ·
  [[system-overview]] · [[webhook-flow]] · [[window-state-machine]]
- API notes: [[webhooks-messages]] · [[messages-send-media]] · [[verification-requests]]
- Phases: [[Phase-0]] · [[Phase-1]] · [[Phase-2]] (current — applicant-details
  implementation green; documentation/commit and provider gates pending)
- Boards: `Canvases/Roadmap.canvas` · `Canvases/Phase-1.canvas` · `Canvases/Phase-2.canvas`

## Standing rules (see CLAUDE.md for full list)
- Webhooks: 200 OK < 5s, persist raw first, process async, dedup on `wamid`,
  validate `X-Hub-Signature-256`.
- 24-hour customer service window: free-form inside, templates outside.
- Calling requires accepted call-permission; recording requires consent capture.
- Every core table carries `tenant_id`; all APIs under `/api/v1`.

#home #dashboard #phase2
