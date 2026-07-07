# WhatsApp Cloud API — Research Reference

Distilled platform facts the whole project depends on. When Meta docs and
observed behavior disagree, escalate to human — never guess.

## Platform fundamentals
- **Cloud API only.** The On-Premises API is deprecated (sunset). All send/receive
  goes through `graph.facebook.com/vXX.X/{phone-number-id}/…`.
- **Meta is NOT a message store.** Messages are delivered via webhook and gone;
  durable history is our responsibility → the Chat Archive persists every raw
  webhook payload before any processing.
- **Webhook delivery is at-least-once.** Duplicates are normal → dedup on the
  message `wamid` (unique index).
- **Webhook security:** every POST carries `X-Hub-Signature-256`
  (HMAC-SHA256 of the raw body with the App Secret). Invalid → 403.
  Verification handshake: GET with `hub.mode`, `hub.verify_token`,
  `hub.challenge` — echo challenge when token matches.
- **Respond fast:** Meta expects 200 within seconds (we budget < 5s) or it
  retries/backs off and can eventually disable the subscription.

## 24-hour customer service window
- A user message opens/refreshes a 24h window. Inside it: free-form messages.
- Outside it: **approved template messages only** (category-priced).
- The window state machine must be explicit in code ([[Phase-0]] invariant).

## Calling (WhatsApp Business Calling API)
- VoIP only — no PSTN. SDP offer/answer over the API, media via WebRTC/SIP.
- Business-initiated calls require an accepted **call permission request**
  (or the 24h callback window after a user call attempt).
- **No native recording.** E2EE means media is only interceptable at OUR
  termination endpoint. Recording pipeline lives at our SIP/WebRTC leg,
  with a consent disclosure played/sent before recording and a consent
  flag stored per recording.

## Pricing / limits (verify per Meta docs at implementation time)
- Conversation/template pricing is category-based (marketing/utility/auth/service).
- Messaging throughput tiers scale with quality rating + verified business.
- Media: uploaded media IDs expire; download URLs are short-lived.

Related: [[ADR-001-stack]] · [[system-overview]] · [[Phase-0]]

#reference #meta-api #webhooks #compliance
