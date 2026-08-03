"""AiSensy webhook signature verification.

AiSensy signs the exact raw request body with HMAC-SHA256 and sends the
hexadecimal digest in ``X-AiSensy-Signature``. Re-serializing JSON before
verification would change the signed bytes and must never be done.
"""

import hashlib
import hmac


def verify_signature(raw_body: bytes, signature_header: str | None, shared_secret: str) -> bool:
    """Return whether ``signature_header`` authenticates ``raw_body``."""
    if not shared_secret or not signature_header:
        return False
    expected = hmac.new(shared_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature_header.lower(), expected)

