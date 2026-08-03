from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.digilocker.client import (
    DigiLockerClient,
    DigiLockerClientError,
    DigiLockerConfigurationError,
)
from core.config import Settings

pytestmark = pytest.mark.unit


def configured_settings() -> Settings:
    return Settings(
        digilocker_client_id="client-test-1",
        digilocker_client_secret="secret-test-1",
        digilocker_redirect_uri="https://hub.example.test/oauth/digilocker/callback",
        digilocker_authorize_url="https://digilocker.example.test/oauth2/authorize",
        digilocker_token_url="https://digilocker.example.test/oauth2/token",
        digilocker_userinfo_url="https://digilocker.example.test/oauth2/user",
        digilocker_scope="openid profile",
    )


def test_authorization_url_uses_code_pkce_state_and_registered_redirect() -> None:
    with DigiLockerClient(settings=configured_settings()) as client:
        url = client.authorization_url(
            state="state-test-1",
            code_challenge="challenge-test-1",
        )

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "digilocker.example.test"
    assert query == {
        "response_type": ["code"],
        "client_id": ["client-test-1"],
        "redirect_uri": ["https://hub.example.test/oauth/digilocker/callback"],
        "state": ["state-test-1"],
        "code_challenge": ["challenge-test-1"],
        "code_challenge_method": ["S256"],
        "scope": ["openid profile"],
    }


def test_exchange_code_returns_identity_and_does_not_expose_tokens() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/oauth2/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "access-secret",
                    "refresh_token": "refresh-secret",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
            )
        if request.url.path == "/oauth2/user":
            assert request.headers["authorization"] == "Bearer access-secret"
            return httpx.Response(
                200,
                json={"digilockerid": "provider-subject-123", "name": "Applicant"},
            )
        return httpx.Response(404)

    with DigiLockerClient(
        settings=configured_settings(), transport=httpx.MockTransport(handler)
    ) as client:
        identity = client.exchange_code("authorization-code", "pkce-verifier")

    assert identity.provider_subject == "provider-subject-123"
    assert not hasattr(identity, "access_token")
    assert len(requests) == 2
    assert requests[0].headers["authorization"].startswith("Basic ")
    assert b"grant_type=authorization_code" in requests[0].content
    assert b"code_verifier=pkce-verifier" in requests[0].content


def test_client_fails_closed_without_partner_configuration() -> None:
    with (
        DigiLockerClient(settings=Settings()) as client,
        pytest.raises(DigiLockerConfigurationError, match="DigiLocker"),
    ):
        client.authorization_url(state="state", code_challenge="challenge")


def test_network_failure_is_wrapped_as_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("provider unavailable", request=request)

    with (
        DigiLockerClient(
            settings=configured_settings(), transport=httpx.MockTransport(handler)
        ) as client,
        pytest.raises(DigiLockerClientError, match="request failed"),
    ):
        client.exchange_code("authorization-code", "pkce-verifier")
