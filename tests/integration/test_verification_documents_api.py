"""Degree-certificate intake through the public verification API."""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.aisensy.client import MediaDownload
from app.archive.storage import LocalStorage
from app.events.queue import QueueRow
from app.main import create_app
from app.verification.models import (
    VerificationAuditEvent,
    VerificationDocument,
    VerificationState,
)
from app.verification.router import get_aisensy_client, get_verification_document_storage
from core.config import get_settings
from core.db import session_scope

pytestmark = pytest.mark.integration

PATH = "/api/v1/verification-requests"
PROJECT_ID = "project-test-1"
MEDIA_ID = "media-degree-certificate-1"
PDF_BYTES = b"%PDF-1.7\ncertificate-test\n%%EOF"
DETAILS = {
    "expected_version": 1,
    "full_name": "Karthik R",
    "registration_number": "12MB1234",
    "course": "MBBS",
    "passing_year": 2022,
    "college_name": "ABC Medical College",
}


class StubAiSensyClient:
    def __init__(self, download: MediaDownload | None = None) -> None:
        self.requests: list[tuple[str, str]] = []
        self.download = download or MediaDownload(
            media_id=MEDIA_ID,
            content=PDF_BYTES,
            content_type="application/pdf",
            content_length=len(PDF_BYTES),
        )

    def get_media(self, project_id: str, media_id: str) -> MediaDownload:
        self.requests.append((project_id, media_id))
        return self.download


def confirmed_request(
    client: TestClient,
    *,
    contact_wa_id: str = "15555550123",
    idempotency_key: str = "document-request-001",
) -> str:
    started = client.post(
        PATH,
        json={"contact_wa_id": contact_wa_id},
        headers={"Idempotency-Key": idempotency_key},
    )
    request_id = str(started.json()["request_id"])
    assert client.patch(f"{PATH}/{request_id}/details", json=DETAILS).status_code == 200
    assert (
        client.post(
            f"{PATH}/{request_id}/confirm-details",
            json={"expected_version": 2},
        ).status_code
        == 200
    )
    return request_id


def make_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    download: MediaDownload | None = None,
) -> tuple[TestClient, StubAiSensyClient, FastAPI]:
    monkeypatch.setenv("AISENSY_PROJECT_ID", PROJECT_ID)
    get_settings.cache_clear()
    stub = StubAiSensyClient(download)
    app = create_app()
    app.dependency_overrides[get_aisensy_client] = lambda: stub
    app.dependency_overrides[get_verification_document_storage] = lambda: LocalStorage(
        str(tmp_path)
    )
    return TestClient(app), stub, app


def test_confirmed_request_accepts_degree_certificate_and_advances(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, stub, app = make_client(monkeypatch, tmp_path)
    request_id = confirmed_request(client)

    response = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": MEDIA_ID},
    )

    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    assert body["request_id"] == request_id
    assert body["document_type"] == "degree_certificate"
    assert body["source_provider"] == "aisensy"
    assert body["source_media_id"] == MEDIA_ID
    assert body["mime_type"] == "application/pdf"
    assert body["file_size"] == len(PDF_BYTES)
    assert body["verification_state"] == "awaiting_identity_verification"
    assert body["request_version"] == 4
    assert "storage_key" not in body
    assert stub.requests == [(PROJECT_ID, MEDIA_ID)]

    reviewed = client.get(f"{PATH}/{request_id}")
    assert reviewed.json()["state"] == VerificationState.AWAITING_IDENTITY_VERIFICATION.value
    assert reviewed.json()["version"] == 4

    with session_scope() as session:
        document = session.scalars(select(VerificationDocument)).one()
        assert document.storage_key
        assert LocalStorage(str(tmp_path)).load(document.storage_key) == PDF_BYTES
        event = session.scalars(
            select(QueueRow).where(
                QueueRow.event_type == "verification_document_attached"
            )
        ).one()
        assert event.payload["payload"]["document_id"] == document.document_id
        assert event.payload["payload"]["source_media_id"] == MEDIA_ID

    app.dependency_overrides.clear()


def test_replayed_media_is_event_free_and_does_not_download_again(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, stub, app = make_client(monkeypatch, tmp_path)
    request_id = confirmed_request(client)
    payload = {"expected_version": 3, "provider_media_id": MEDIA_ID}

    first = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json=payload,
    )
    replay = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json=payload,
    )

    assert first.status_code == 201
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert stub.requests == [(PROJECT_ID, MEDIA_ID)]
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(VerificationDocument)) == 1
        assert (
            session.scalar(
                select(func.count())
                .select_from(VerificationAuditEvent)
                .where(
                    VerificationAuditEvent.event_type
                    == "verification_document_attached"
                )
            )
            == 1
        )

    app.dependency_overrides.clear()


def test_degree_certificate_is_rejected_before_download_in_wrong_state(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, stub, app = make_client(monkeypatch, tmp_path)
    started = client.post(
        PATH,
        json={"contact_wa_id": "15555550123"},
        headers={"Idempotency-Key": "document-wrong-state-001"},
    )
    request_id = started.json()["request_id"]

    response = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 1, "provider_media_id": MEDIA_ID},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_verification_state"
    assert stub.requests == []
    assert client.get(f"{PATH}/{request_id}").json()["version"] == 1

    app.dependency_overrides.clear()


def test_spoofed_document_is_rejected_without_persistence_or_transition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    spoofed = b"<html>not a certificate</html>"
    client, stub, app = make_client(
        monkeypatch,
        tmp_path,
        MediaDownload(
            media_id=MEDIA_ID,
            content=spoofed,
            content_type="application/pdf",
            content_length=len(spoofed),
        ),
    )
    request_id = confirmed_request(client)

    response = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": MEDIA_ID},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "verification_validation_error"
    assert stub.requests == [(PROJECT_ID, MEDIA_ID)]
    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["state"] == "awaiting_degree_certificate"
    assert reviewed["version"] == 3
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(VerificationDocument)) == 0
    assert list(tmp_path.rglob("*")) == []

    app.dependency_overrides.clear()


def test_media_already_attached_to_another_request_is_rejected_without_redownload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, stub, app = make_client(monkeypatch, tmp_path)
    first_request_id = confirmed_request(client)
    second_request_id = confirmed_request(
        client,
        contact_wa_id="15555550124",
        idempotency_key="document-request-002",
    )
    payload = {"expected_version": 3, "provider_media_id": MEDIA_ID}
    assert (
        client.post(
            f"{PATH}/{first_request_id}/documents/degree-certificate",
            json=payload,
        ).status_code
        == 201
    )

    response = client.post(
        f"{PATH}/{second_request_id}/documents/degree-certificate",
        json=payload,
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "verification_document_conflict"
    assert stub.requests == [(PROJECT_ID, MEDIA_ID)]
    reviewed = client.get(f"{PATH}/{second_request_id}").json()
    assert reviewed["state"] == "awaiting_degree_certificate"
    assert reviewed["version"] == 3

    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("download", "expected_mime", "extension"),
    [
        (
            MediaDownload(
                media_id=MEDIA_ID,
                content=b"%PDF-1.7\ntest\n%%EOF",
                content_type="application/octet-stream",
                content_length=19,
            ),
            "application/pdf",
            ".pdf",
        ),
        (
            MediaDownload(
                media_id=MEDIA_ID,
                content=b"\xff\xd8\xff\xe0jpeg-test",
                content_type="image/jpeg",
                content_length=13,
            ),
            "image/jpeg",
            ".jpg",
        ),
        (
            MediaDownload(
                media_id=MEDIA_ID,
                content=b"\x89PNG\r\n\x1a\npng-test",
                content_type="image/png",
                content_length=16,
            ),
            "image/png",
            ".png",
        ),
    ],
)
def test_supported_document_types_are_detected_from_bytes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    download: MediaDownload,
    expected_mime: str,
    extension: str,
) -> None:
    client, _stub, app = make_client(monkeypatch, tmp_path, download)
    request_id = confirmed_request(client)

    response = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": MEDIA_ID},
    )

    assert response.status_code == 201
    assert response.json()["mime_type"] == expected_mime
    with session_scope() as session:
        document = session.scalars(select(VerificationDocument)).one()
        assert document.storage_key.endswith(extension)

    app.dependency_overrides.clear()


def test_missing_project_api_password_fails_closed_without_network(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("AISENSY_PROJECT_ID", PROJECT_ID)
    monkeypatch.delenv("AISENSY_PROJECT_API_PASSWORD", raising=False)
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_verification_document_storage] = lambda: LocalStorage(
        str(tmp_path)
    )
    client = TestClient(app)
    request_id = confirmed_request(client)

    response = client.post(
        f"{PATH}/{request_id}/documents/degree-certificate",
        json={"expected_version": 3, "provider_media_id": MEDIA_ID},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "aisensy_not_configured"
    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["state"] == "awaiting_degree_certificate"
    assert reviewed["version"] == 3

    app.dependency_overrides.clear()
