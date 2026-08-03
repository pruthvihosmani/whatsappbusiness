from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.aisensy.client import MediaDownload
from app.archive.storage import LocalStorage
from app.digilocker.client import DigiLockerIdentity
from app.digilocker.dependencies import get_digilocker_client
from app.main import create_app
from app.verification.models import VerificationEmailChallenge
from app.verification.router import (
    get_aisensy_client,
    get_verification_document_storage,
    get_verification_email_sender,
)
from core.config import get_settings
from core.db import session_scope

pytestmark = pytest.mark.integration

PATH = "/api/v1/verification-requests"
PDF_BYTES = b"%PDF-1.7\nemail-test\n%%EOF"


class StubAiSensyClient:
    def get_media(self, project_id: str, media_id: str) -> MediaDownload:
        return MediaDownload(
            media_id=media_id,
            content=PDF_BYTES,
            content_type="application/pdf",
            content_length=len(PDF_BYTES),
        )


class StubDigiLockerClient:
    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        return f"https://digilocker.example.test/authorize?state={state}"

    def exchange_code(self, code: str, code_verifier: str) -> DigiLockerIdentity:
        return DigiLockerIdentity(provider_subject="digilocker-email-subject")


class StubEmailSender:
    def __init__(self) -> None:
        self.deliveries: list[tuple[str, str, int]] = []

    def send_verification_code(
        self, *, recipient: str, code: str, expires_minutes: int
    ) -> None:
        self.deliveries.append((recipient, code, expires_minutes))


def make_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[TestClient, StubEmailSender, FastAPI]:
    monkeypatch.setenv("AISENSY_PROJECT_ID", "project-test-1")
    monkeypatch.setenv("VERIFICATION_EMAIL_OTP_PEPPER", "test-pepper-value")
    get_settings.cache_clear()
    app = create_app()
    email_sender = StubEmailSender()
    app.dependency_overrides[get_aisensy_client] = lambda: StubAiSensyClient()
    app.dependency_overrides[get_verification_document_storage] = lambda: LocalStorage(
        str(tmp_path)
    )
    app.dependency_overrides[get_digilocker_client] = lambda: StubDigiLockerClient()
    app.dependency_overrides[get_verification_email_sender] = lambda: email_sender
    return TestClient(app), email_sender, app


def request_awaiting_email(client: TestClient) -> str:
    started = client.post(
        PATH,
        json={"contact_wa_id": "15555550123"},
        headers={"Idempotency-Key": "email-request-001"},
    )
    request_id = str(started.json()["request_id"])
    assert (
        client.patch(
            f"{PATH}/{request_id}/details",
            json={
                "expected_version": 1,
                "full_name": "Karthik R",
                "registration_number": "12MB1234",
                "course": "MBBS",
                "passing_year": 2022,
                "college_name": "ABC Medical College",
            },
        ).status_code
        == 200
    )
    assert client.post(
        f"{PATH}/{request_id}/confirm-details", json={"expected_version": 2}
    ).status_code == 200
    assert client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": "email-media-1"},
    ).status_code == 201
    identity = client.post(
        f"{PATH}/{request_id}/identity/digilocker/start",
        json={"expected_version": 4},
    )
    state_value = parse_qs(urlparse(identity.json()["authorization_url"]).query)["state"][0]
    assert client.get(
        "/oauth/digilocker/callback",
        params={"state": state_value, "code": "email-authorization-code"},
    ).status_code == 200
    return request_id


def test_email_challenge_hashes_code_limits_attempts_and_advances(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, sender, app = make_client(monkeypatch, tmp_path)
    request_id = request_awaiting_email(client)

    sent = client.post(
        f"{PATH}/{request_id}/email/challenges",
        json={"expected_version": 6, "email": "Applicant@Example.COM"},
    )

    assert sent.status_code == 201
    sent_body = sent.json()
    assert sent_body["masked_email"] == "a*******t@example.com"
    assert sent_body["request_version"] == 7
    assert "code" not in sent_body
    assert len(sender.deliveries) == 1
    recipient, actual_code, expires_minutes = sender.deliveries[0]
    assert recipient == "applicant@example.com"
    assert len(actual_code) == 6 and actual_code.isdigit()
    assert expires_minutes == 10

    wrong = client.post(
        f"{PATH}/{request_id}/email/challenges/{sent_body['challenge_id']}/verify",
        json={"expected_version": 7, "code": "000000" if actual_code != "000000" else "111111"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "verification_email_code_invalid"

    verified = client.post(
        f"{PATH}/{request_id}/email/challenges/{sent_body['challenge_id']}/verify",
        json={"expected_version": 7, "code": actual_code},
    )
    assert verified.status_code == 200
    assert verified.json()["verification_state"] == "awaiting_payment_proof"
    assert verified.json()["request_version"] == 8
    assert "email" not in verified.json()

    with session_scope() as session:
        challenge = session.scalars(select(VerificationEmailChallenge)).one()
        assert challenge.email == "applicant@example.com"
        assert challenge.code_hash != actual_code
        assert actual_code not in challenge.code_hash
        assert challenge.attempts == 1
        assert challenge.consumed_at is not None

    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["state"] == "awaiting_payment_proof"
    assert reviewed["email_verified_at"] is not None
    assert "verified_email" not in reviewed

    replay = client.post(
        f"{PATH}/{request_id}/email/challenges/{sent_body['challenge_id']}/verify",
        json={"expected_version": 8, "code": actual_code},
    )
    assert replay.status_code == 409

    app.dependency_overrides.clear()
