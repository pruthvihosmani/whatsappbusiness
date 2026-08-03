# Verification Document API

## Attach degree certificate

```http
POST /api/v1/verification-requests/{request_id}/documents/degree-certificate
Content-Type: application/json

{"expected_version":3,"provider_media_id":"<aisensy-media-id>"}
```

The request must currently be `awaiting_degree_certificate`. A new attachment
returns `201`; an exact retry returns `200` and the same response without
another AiSensy download or lifecycle event.

```json
{
  "document_id": "7ecb180b-b1f7-4be4-b5ec-03f08889e738",
  "request_id": "19d37d49-f7b9-494f-863a-62b5d94a8fb0",
  "document_type": "degree_certificate",
  "source_provider": "aisensy",
  "source_media_id": "<aisensy-media-id>",
  "mime_type": "application/pdf",
  "file_size": 48291,
  "sha256": "<64 lowercase hex characters>",
  "verification_state": "awaiting_identity_verification",
  "request_version": 4,
  "created_at": "2026-07-22T11:30:00Z"
}
```

The API never returns `storage_key`. Responses are private and non-cacheable.

## Validation and errors

- Media ID: 1–128 ASCII letters, digits, `.`, `_`, `:`, or `-`.
- Content: PDF, JPEG, or PNG; nonempty; maximum 10 MiB; declared MIME must
  match detected magic bytes. Generic `application/octet-stream` is accepted
  only when the bytes identify an allowed type.
- `404`: request is absent.
- `409 invalid_verification_state`: upload is not currently allowed.
- `409 version_conflict`: the caller must reload the request.
- `409 verification_document_conflict`: provider media belongs to another
  request.
- `422 verification_validation_error`: invalid/spoofed/truncated document or
  missing project ID.
- `502 aisensy_api_error`: AiSensy rejected or failed the media request.
- `502 aisensy_client_error`: the AiSensy network request could not complete.
- `503 aisensy_not_configured`: Project API password is unavailable.

This command is an internal workflow API. It is not a public upload endpoint
and must be invoked only by an authenticated provider adapter once the real
file-message schema is approved.

Links: [[Phase-3]] · [[ADR-005-verification-document-lifecycle]] ·
[[aisensy-project-webhook-media]]

#api #phase3 #verification #documents
