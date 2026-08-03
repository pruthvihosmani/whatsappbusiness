import hashlib
import hmac

import pytest

from app.aisensy.security import verify_signature

pytestmark = pytest.mark.unit

SECRET = "test-webhook-secret"
BODY = b'{"id":"notification-1","topic":"message.sender.user"}'


def sign(body: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature_passes() -> None:
    assert verify_signature(BODY, sign(BODY), SECRET)


def test_uppercase_hex_signature_passes() -> None:
    assert verify_signature(BODY, sign(BODY).upper(), SECRET)


def test_tampered_body_fails() -> None:
    assert not verify_signature(BODY + b" ", sign(BODY), SECRET)


def test_missing_signature_fails() -> None:
    assert not verify_signature(BODY, None, SECRET)


def test_empty_secret_fails_closed() -> None:
    assert not verify_signature(BODY, sign(BODY, ""), "")


def test_meta_style_prefix_is_not_accepted() -> None:
    assert not verify_signature(BODY, f"sha256={sign(BODY)}", SECRET)
