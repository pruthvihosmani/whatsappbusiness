import pytest
from fastapi.testclient import TestClient

from app.main import create_app

pytestmark = pytest.mark.unit


def test_healthz_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_correlation_id_echoed() -> None:
    client = TestClient(create_app())
    response = client.get("/healthz", headers={"x-request-id": "test-cid-123"})
    assert response.headers["x-request-id"] == "test-cid-123"


def test_correlation_id_generated_when_absent() -> None:
    client = TestClient(create_app())
    response = client.get("/healthz")
    assert response.headers["x-request-id"]
