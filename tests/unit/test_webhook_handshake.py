from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.config import get_settings

pytestmark = pytest.mark.unit

VERIFY_TOKEN = "my-verify-token"
PATH = "/api/v1/webhooks/whatsapp"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("WEBHOOK_VERIFY_TOKEN", VERIFY_TOKEN)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def test_handshake_echoes_challenge(client: TestClient) -> None:
    response = client.get(
        PATH,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": VERIFY_TOKEN,
            "hub.challenge": "1158201444",
        },
    )
    assert response.status_code == 200
    assert response.text == "1158201444"


def test_handshake_wrong_token_403(client: TestClient) -> None:
    response = client.get(
        PATH,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "1158201444",
        },
    )
    assert response.status_code == 403


def test_handshake_wrong_mode_403(client: TestClient) -> None:
    response = client.get(
        PATH,
        params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": VERIFY_TOKEN,
            "hub.challenge": "1158201444",
        },
    )
    assert response.status_code == 403


def test_handshake_unconfigured_token_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBHOOK_VERIFY_TOKEN", "")
    get_settings.cache_clear()
    client = TestClient(create_app())
    response = client.get(
        PATH,
        params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "x"},
    )
    assert response.status_code == 403
    get_settings.cache_clear()
