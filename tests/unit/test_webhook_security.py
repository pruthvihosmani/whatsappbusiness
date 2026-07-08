import hashlib
import hmac

import pytest

from app.webhooks.security import verify_signature

pytestmark = pytest.mark.unit

SECRET = "test-app-secret"
BODY = b'{"object":"whatsapp_business_account","entry":[]}'


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature_passes() -> None:
    assert verify_signature(BODY, sign(BODY), SECRET)


def test_wrong_secret_fails() -> None:
    assert not verify_signature(BODY, sign(BODY, "other-secret"), SECRET)


def test_tampered_body_fails() -> None:
    assert not verify_signature(BODY + b" ", sign(BODY), SECRET)


def test_missing_header_fails() -> None:
    assert not verify_signature(BODY, None, SECRET)


def test_missing_prefix_fails() -> None:
    digest = hmac.new(SECRET.encode(), BODY, hashlib.sha256).hexdigest()
    assert not verify_signature(BODY, digest, SECRET)


def test_empty_secret_fails_closed() -> None:
    assert not verify_signature(BODY, sign(BODY, ""), "")
