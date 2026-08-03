# Degree Verification — Remaining SDLC Epics

## Epic 4: DigiLocker Identity Consent

### Story 4.1: Configurable DigiLocker OAuth Client

Implement a real HTTP client for partner-configured authorization, token, and
OpenID user-info endpoints. Fail closed when onboarding credentials or approved
endpoint URLs are absent.

### Story 4.2: Identity Authorization Start and Callback

Create short-lived state and PKCE sessions, return the DigiLocker consent URL,
exchange a valid callback code, hash the provider subject, discard tokens, and
advance the workflow without handling Aadhaar or OTP.

### Story 4.3: Identity Security Audit and Failure Paths

Enforce state expiry/single use, request-state guards, replay rejection,
correlation-aware lifecycle events, private responses, and provider-safe errors.

## Epic 5: Email Ownership Verification

### Story 5.1: Email Challenge and SMTP Provider

Generate cryptographic six-digit challenges, store only a keyed hash, send via
a configured SMTP provider, and expire challenges without logging or returning
the code.

### Story 5.2: Email Verification Attempts and Transition

Verify a challenge with bounded attempts and optimistic concurrency, retain the
verified address for notifications, and advance to payment-proof collection.

## Epic 6: Payment Proof and Submission

### Story 6.1: Payment Proof Media Intake

Reuse the AiSensy media boundary for a validated PDF/JPEG/PNG payment proof and
advance to final review with idempotent retry behavior.

### Story 6.2: Final Review Submission and Reference

Require explicit applicant confirmation, create an opaque unique reference,
persist submission time, emit the handoff event, and expose a safe status view.

## Epic 7: University Status and Clarification

### Story 7.1: Fail Closed Operator Status Boundary

Authenticate internal status commands with a configured secret and enforce only
legal Submitted, Under Review, Clarification Required, and Verified transitions.

### Story 7.2: Applicant Status Tracking

Return reference, current state, timestamps, and safe clarification instructions
without exposing applicant details, document paths, provider tokens, or secrets.

### Story 7.3: Versioned Clarification Reupload

Allow a new degree certificate only while clarification is required, supersede
the previous revision, and return the request to Under Review without losing
document history.

### Story 7.4: Production Readiness and Retention Gates

Add migrations, full tests, API/ADR/phase documentation, encrypted-storage and
malware-scanning gates, provider onboarding checklist, and rollback validation.
