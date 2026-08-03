from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.aisensy.client import MediaDownload
from app.archive.storage import LocalStorage
from app.digilocker.client import DigiLockerIdentity
from app.digilocker.dependencies import get_digilocker_client
from app.main import create_app
from app.verification.models import (
    VerificationAuditEvent,
    VerificationIdentitySession,
)
from app.verification.router import get_aisensy_client, get_verification_document_storage
from core.config import get_settings
from core.db import session_scope

pytestmark = pytest.mark.integration

PATH = "/api/v1/verification-requests"
PDF_BYTES = b"%PDF-1.7\nidentity-test\n%%EOF"


class StubAiSensyClient:
    def get_media(self, project_id: str, media_id: str) -> MediaDownload:
        return MediaDownload(
            media_id=media_id,
            content=PDF_BYTES,
            content_type="application/pdf",
            content_length=len(PDF_BYTES),
        )


class StubDigiLockerClient:
    def __init__(self) -> None:
        self.authorization_requests: list[tuple[str, str]] = []
        self.exchange_requests: list[tuple[str, str]] = []

    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        self.authorization_requests.append((state, code_challenge))
        return str(
            f"https://digilocker.example.test/authorize?state={state}"
            f"&code_challenge={code_challenge}"
        )

    def exchange_code(self, code: str, code_verifier: str) -> DigiLockerIdentity:
        self.exchange_requests.append((code, code_verifier))
        return DigiLockerIdentity(provider_subject="digilocker-subject-123")


def make_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[TestClient, StubDigiLockerClient, FastAPI]:
    monkeypatch.setenv("AISENSY_PROJECT_ID", "project-test-1")
    get_settings.cache_clear()
    app = create_app()
    digilocker = StubDigiLockerClient()
    app.dependency_overrides[get_aisensy_client] = lambda: StubAiSensyClient()
    app.dependency_overrides[get_verification_document_storage] = lambda: LocalStorage(
        str(tmp_path)
    )
    app.dependency_overrides[get_digilocker_client] = lambda: digilocker
    return TestClient(app), digilocker, app


def request_awaiting_identity(client: TestClient) -> str:
    started = client.post(
        PATH,
        json={"contact_wa_id": "15555550123"},
        headers={"Idempotency-Key": "identity-request-001"},
    )
    request_id = str(started.json()["request_id"])
    details = {
        "expected_version": 1,
        "full_name": "Karthik R",
        "registration_number": "12MB1234",
        "course": "MBBS",
        "passing_year": 2022,
        "college_name": "ABC Medical College",
    }
    assert client.patch(f"{PATH}/{request_id}/details", json=details).status_code == 200
    assert (
        client.post(
            f"{PATH}/{request_id}/confirm-details",
            json={"expected_version": 2},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{PATH}/{request_id}/documents/degree-certificate",
            json={"expected_version": 3, "provider_media_id": "identity-media-1"},
        ).status_code
        == 201
    )
    return request_id


def test_digilocker_consent_callback_verifies_identity_without_persisting_tokens(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, digilocker, app = make_client(monkeypatch, tmp_path)
    request_id = request_awaiting_identity(client)

    started = client.post(
        f"{PATH}/{request_id}/identity/digilocker/start",
        json={"expected_version": 4},
    )

    assert started.status_code == 201
    start_body: dict[str, Any] = started.json()
    assert start_body["request_id"] == request_id
    assert start_body["request_version"] == 5
    assert start_body["verification_state"] == "awaiting_identity_verification"
    assert start_body["authorization_url"].startswith("https://")
    query = parse_qs(urlparse(start_body["authorization_url"]).query)
    raw_state = query["state"][0]
    assert len(digilocker.authorization_requests) == 1

    callback = client.get(
        "/oauth/digilocker/callback",
        params={"state": raw_state, "code": "authorization-code-1"},
    )

    assert callback.status_code == 200
    assert callback.json()["request_id"] == request_id
    assert callback.json()["verification_state"] == "awaiting_email_verification"
    assert callback.json()["request_version"] == 6
    assert len(digilocker.exchange_requests) == 1
    assert digilocker.exchange_requests[0][0] == "authorization-code-1"

    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["state"] == "awaiting_email_verification"
    assert reviewed["version"] == 6
    assert reviewed["identity_verified_at"] is not None
    with session_scope() as session:
        identity_session = session.scalars(select(VerificationIdentitySession)).one()
        assert identity_session.state_hash != raw_state
        assert identity_session.code_verifier is None
        assert identity_session.consumed_at is not None
        assert not hasattr(identity_session, "access_token")
        assert not hasattr(identity_session, "refresh_token")
        assert (
            session.scalar(
                select(func.count())
                .select_from(VerificationAuditEvent)
                .where(
                    VerificationAuditEvent.event_type
                    == "verification_identity_verified"
                )
            )
            == 1
        )

    replay = client.get(
        "/oauth/digilocker/callback",
        params={"state": raw_state, "code": "authorization-code-1"},
    )
    assert replay.status_code == 409
    assert len(digilocker.exchange_requests) == 1

    app.dependency_overrides.clear()
