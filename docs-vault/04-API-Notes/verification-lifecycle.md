# Complete Verification Lifecycle API

All business commands are under `/api/v1/verification-requests` except the
registered DigiLocker callback at `/oauth/digilocker/callback`.

| Method | Path suffix | Result |
|---|---|---|
| `POST` | `/{id}/identity/digilocker/start` | Short-lived consent URL |
| `GET` | `/oauth/digilocker/callback` | Consume state/code; identity verified |
| `POST` | `/{id}/email/challenges` | Send code; return masked address |
| `POST` | `/{id}/email/challenges/{challenge}/verify` | Verify email ownership |
| `POST` | `/{id}/documents/payment-proof` | Store payment proof; final review |
| `POST` | `/{id}/submit` | Create immutable reference and submit |
| `GET` | `/{id}/status` | PII-minimized applicant status |
| `POST` | `/{id}/status` | Authenticated operator status command |
| `POST` | `/{id}/documents/degree-certificate` | Initial or clarification revision |

Every mutating applicant command carries `expected_version`. PII-bearing
responses are non-cacheable. Provider/internal failures use stable codes and
never convert missing configuration into success.

The status command requires `X-Verification-Admin-Token` and only permits:

- Submitted → Under Review
- Under Review → Clarification Required, with an approved reason code
- Clarification Required → Under Review through a new degree certificate
- Under Review → Verified Successfully

The token is an interim development/internal boundary. Do not expose these APIs
to the internet until tenant authentication, authorization, rate limiting, and
production ingress controls are implemented.

Links: [[Phase-4]] · [[Phase-5]] · [[Phase-6]] · [[Phase-7]] ·
[[ADR-006-complete-verification-boundaries]]

#api #verification #lifecycle #status
