# Phase 4 — DigiLocker Identity Consent

**Status:** implementation complete; partner onboarding required for live use · **Date:** 2026-07-22

Implemented HTTPS-only configurable Requester endpoints, authorization code +
PKCE, ten-minute hashed state sessions, single-use callbacks, provider subject
hashing, token discard, optimistic versions, audit/outbox events, and controlled
502/503 failures. Success advances `awaiting_identity_verification` to
`awaiting_email_verification`.

DigiLocker owns its Aadhaar and OTP screens. This application does not request,
receive, log, or store either value. Live use requires organization approval,
registered redirect URI, partner-issued client credentials, and current endpoint
values from the DigiLocker/API Setu console.

Links: [[ADR-006-complete-verification-boundaries]] · [[verification-lifecycle]] · [[Phase-5]]

#phase4 #digilocker #oauth #identity
