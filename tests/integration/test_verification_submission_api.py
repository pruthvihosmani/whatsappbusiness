from pathlib import Path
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
from app.verification.models import VerificationDocument, VerificationStatusEvent
from app.verification.router import (
    get_aisensy_client,
    get_verification_document_storage,
    get_verification_email_sender,
)
from core.config import get_settings
from core.db import session_scope

pytestmark = pytest.mark.integration

PATH = "/api/v1/verification-requests"


class StubAiSensyClient:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []

    def get_media(self, project_id: str, media_id: str) -> MediaDownload:
        self.requests.append((project_id, media_id))
        content = b"%PDF-1.7\n" + media_id.encode() + b"\n%%EOF"
        return MediaDownload(
            media_id=media_id,
            content=content,
            content_type="application/pdf",
            content_length=len(content),
        )


class StubDigiLockerClient:
    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        return f"https://digilocker.example.test/authorize?state={state}"

    def exchange_code(self, code: str, code_verifier: str) -> DigiLockerIdentity:
        return DigiLockerIdentity(provider_subject="submission-subject")


class StubEmailSender:
    def __init__(self) -> None:
        self.code = ""

    def send_verification_code(
        self, *, recipient: str, code: str, expires_minutes: int
    ) -> None:
        self.code = code


def make_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[TestClient, StubAiSensyClient, StubEmailSender, FastAPI]:
    monkeypatch.setenv("AISENSY_PROJECT_ID", "project-test-1")
    monkeypatch.setenv("VERIFICATION_EMAIL_OTP_PEPPER", "test-pepper-value")
    monkeypatch.setenv("VERIFICATION_ADMIN_TOKEN", "test-admin-token-value")
    get_settings.cache_clear()
    app = create_app()
    aisensy = StubAiSensyClient()
    email_sender = StubEmailSender()
    app.dependency_overrides[get_aisensy_client] = lambda: aisensy
    app.dependency_overrides[get_verification_document_storage] = lambda: LocalStorage(
        str(tmp_path)
    )
    app.dependency_overrides[get_digilocker_client] = lambda: StubDigiLockerClient()
    app.dependency_overrides[get_verification_email_sender] = lambda: email_sender
    return TestClient(app), aisensy, email_sender, app


def request_awaiting_payment(client: TestClient, email_sender: StubEmailSender) -> str:
    request_id = str(
        client.post(
            PATH,
            json={"contact_wa_id": "15555550123"},
            headers={"Idempotency-Key": "submission-request-001"},
        ).json()["request_id"]
    )
    assert client.patch(
        f"{PATH}/{request_id}/details",
        json={
            "expected_version": 1,
            "full_name": "Karthik R",
            "registration_number": "12MB1234",
            "course": "MBBS",
            "passing_year": 2022,
            "college_name": "ABC Medical College",
        },
    ).status_code == 200
    assert client.post(
        f"{PATH}/{request_id}/confirm-details", json={"expected_version": 2}
    ).status_code == 200
    assert client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": "degree-media-1"},
    ).status_code == 201
    identity = client.post(
        f"{PATH}/{request_id}/identity/digilocker/start",
        json={"expected_version": 4},
    )
    state_value = parse_qs(urlparse(identity.json()["authorization_url"]).query)["state"][0]
    assert client.get(
        "/oauth/digilocker/callback",
        params={"state": state_value, "code": "submission-code"},
    ).status_code == 200
    challenge = client.post(
        f"{PATH}/{request_id}/email/challenges",
        json={"expected_version": 6, "email": "applicant@example.com"},
    )
    assert challenge.status_code == 201
    assert client.post(
        f"{PATH}/{request_id}/email/challenges/{challenge.json()['challenge_id']}/verify",
        json={"expected_version": 7, "code": email_sender.code},
    ).status_code == 200
    return request_id


def test_payment_proof_then_explicit_submission_creates_reference_and_status(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, aisensy, email_sender, app = make_client(monkeypatch, tmp_path)
    request_id = request_awaiting_payment(client, email_sender)

    payment = client.post(
        f"{PATH}/{request_id}/documents/payment-proof",
        json={"expected_version": 8, "provider_media_id": "payment-media-1"},
    )

    assert payment.status_code == 201
    assert payment.json()["document_type"] == "payment_proof"
    assert payment.json()["verification_state"] == "awaiting_review_confirmation"
    assert payment.json()["request_version"] == 9
    assert "storage_key" not in payment.json()

    submitted = client.post(
        f"{PATH}/{request_id}/submit",
        json={"expected_version": 9, "confirmed": True},
    )
    assert submitted.status_code == 200
    body = submitted.json()
    assert body["verification_state"] == "submitted"
    assert body["request_version"] == 10
    assert body["reference_number"].startswith("VRF-")
    assert body["submitted_at"] is not None

    replay = client.post(
        f"{PATH}/{request_id}/submit",
        json={"expected_version": 9, "confirmed": True},
    )
    assert replay.status_code == 200
    assert replay.json() == body
    assert aisensy.requests == [
        ("project-test-1", "degree-media-1"),
        ("project-test-1", "payment-media-1"),
    ]
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(VerificationDocument)) == 2

    public_status = client.get(f"{PATH}/{request_id}/status")
    assert public_status.status_code == 200
    assert public_status.json()["reference_number"] == body["reference_number"]
    assert public_status.json()["verification_state"] == "submitted"
    assert "full_name" not in public_status.json()
    assert "verified_email" not in public_status.json()

    unauthenticated = client.post(
        f"{PATH}/{request_id}/status",
        json={"expected_version": 10, "status": "under_review"},
    )
    assert unauthenticated.status_code == 403

    under_review = client.post(
        f"{PATH}/{request_id}/status",
        headers={"X-Verification-Admin-Token": "test-admin-token-value"},
        json={"expected_version": 10, "status": "under_review"},
    )
    assert under_review.status_code == 200
    assert under_review.json()["verification_state"] == "under_review"
    assert under_review.json()["request_version"] == 11

    clarification = client.post(
        f"{PATH}/{request_id}/status",
        headers={"X-Verification-Admin-Token": "test-admin-token-value"},
        json={
            "expected_version": 11,
            "status": "clarification_required",
            "reason_code": "document_unreadable",
        },
    )
    assert clarification.status_code == 200
    assert clarification.json()["verification_state"] == "clarification_required"
    assert clarification.json()["clarification_reason"] == "document_unreadable"

    replacement = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 12, "provider_media_id": "degree-media-2"},
    )
    assert replacement.status_code == 201
    assert replacement.json()["verification_state"] == "under_review"
    assert replacement.json()["request_version"] == 13

    verified = client.post(
        f"{PATH}/{request_id}/status",
        headers={"X-Verification-Admin-Token": "test-admin-token-value"},
        json={"expected_version": 13, "status": "verified_successfully"},
    )
    assert verified.status_code == 200
    assert verified.json()["verification_state"] == "verified_successfully"
    assert verified.json()["request_version"] == 14

    final_status = client.get(f"{PATH}/{request_id}/status").json()
    assert final_status["verification_state"] == "verified_successfully"
    assert final_status["next_action"] == "completed"
    with session_scope() as session:
        documents = list(
            session.scalars(
                select(VerificationDocument)
                .where(VerificationDocument.document_type == "degree_certificate")
                .order_by(VerificationDocument.revision)
            )
        )
        assert [document.revision for document in documents] == [1, 2]
        assert documents[0].superseded_at is not None
        assert documents[1].superseded_at is None
        assert session.scalar(select(func.count()).select_from(VerificationStatusEvent)) == 4

    app.dependency_overrides.clear()
