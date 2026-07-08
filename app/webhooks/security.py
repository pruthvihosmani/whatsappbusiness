"""Webhook signature validation (Meta X-Hub-Signature-256).

Meta signs the raw request body with HMAC-SHA256 using the App Secret and
sends `X-Hub-Signature-256: sha256=<hexdigest>`. We verify against the raw
bytes exactly as received — any re-serialization would change the digest.
"""

import hashlib
import hmac

SIGNATURE_PREFIX = "sha256="


def verify_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """True iff the header is a valid HMAC-SHA256 of raw_body under app_secret.

    Fails closed: missing header, malformed header, or empty app_secret all
    return False — an unsigned webhook is never trusted.
    """
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith(SIGNATURE_PREFIX):
        return False
    provided = signature_header[len(SIGNATURE_PREFIX) :]
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided, expected)
