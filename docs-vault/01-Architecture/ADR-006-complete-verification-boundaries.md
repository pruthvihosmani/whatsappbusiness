# ADR-006 — Complete Verification Provider Boundaries

**Status:** Accepted · **Date:** 2026-07-22 · **Phases:** [[Phase-4]]–[[Phase-7]]

## Decision

- DigiLocker identity uses Requester OAuth 2.0/OpenID Connect with authorization
  code + PKCE. DigiLocker handles Aadhaar and OTP on its own domain. This service
  stores only a hashed subject and verification timestamp; authorization codes,
  access tokens, refresh tokens, Aadhaar values, and OTPs are never persisted.
- Email ownership uses a cryptographically generated six-digit code delivered
  through configured SMTP. PostgreSQL stores only an HMAC keyed by a dedicated
  pepper, with ten-minute expiry, single use, and five attempts.
- Degree certificate and payment proof use the AiSensy Project API media
  boundary and private `Storage`. File signature, MIME, size, hash, state,
  version, and replay protections are enforced before progression.
- Final submission creates an opaque applicant reference and an outbox event.
  No university success is inferred from submission.
- University status changes are legal-state commands behind a fail-closed
  administrator token. Production must replace this interim internal boundary
  with workforce SSO or service identity and authorization policy.
- Clarification retains document history: the current degree certificate is
  superseded and a new immutable revision returns the request to review.

## Consequences and live gates

The full local workflow is deterministic and testable, but live provider
completion still requires approved DigiLocker Requester credentials/endpoints,
SMTP credentials, AiSensy file-message mapping, and an official RGUHS/eLocker
API contract or an approved human-operations process. The system never reports
`verified_successfully` without an authenticated status command.

Production also requires authenticated tenant principals on internal workflow
commands, encrypted private object storage, malware quarantine, access audit,
retention/erasure approval, callback access-log redaction, and secret-manager
injection.

Official DigiLocker references:

- [Requester integration](https://www.digilocker.gov.in/web/partners/requesters)
- [API Setu DigiLocker resources](https://apisetu.gov.in/digilocker)

Links: [[verification-lifecycle]] · [[ADR-004-aisensy-provider-boundary]] ·
[[ADR-005-verification-document-lifecycle]]

#adr #verification #digilocker #email #status #security
