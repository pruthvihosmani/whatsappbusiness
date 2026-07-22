"""Degree-verification details workflow against real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.events.queue import PollingQueue, QueueRow
from app.main import create_app
from app.verification.models import (
    VerificationAuditEvent,
    VerificationRequest,
    VerificationState,
)
from app.worker import run_once
from core.db import get_session_factory, session_scope

pytestmark = pytest.mark.integration

PATH = "/api/v1/verification-requests"
WA_ID = "15555550123"
DETAILS = {
    "expected_version": 1,
    "full_name": "  Karthik   R ",
    "registration_number": "12MB1234",
    "course": "MBBS",
    "passing_year": 2022,
    "college_name": "  ABC   Medical College ",
}


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def start(
    client: TestClient,
    key: str = "verify-request-001",
    request_id: str | None = None,
) -> Any:
    headers = {"Idempotency-Key": key}
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    return client.post(
        PATH,
        json={"contact_wa_id": WA_ID},
        headers=headers,
    )


def test_start_is_idempotent_and_emits_one_creation_event(client: TestClient) -> None:
    barrier = Barrier(2)

    def concurrent_start() -> Any:
        with TestClient(create_app()) as concurrent_client:
            barrier.wait()
            return start(concurrent_client)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = list(pool.map(lambda _index: concurrent_start(), range(2)))

    assert {first.status_code, replay.status_code} == {200, 201}
    assert replay.json() == first.json()
    assert first.json()["state"] == VerificationState.COLLECTING_DETAILS.value
    assert first.json()["version"] == 1
    assert "tenant_id" not in first.json()
    assert "idempotency_key_hash" not in first.json()

    with session_scope() as session:
        assert session.scalar(select(func.count(VerificationRequest.id))) == 1
        events = session.scalars(
            select(QueueRow).where(
                QueueRow.event_type == "verification_request_created"
            )
        ).all()
        assert len(events) == 1
        assert session.scalar(select(func.count(VerificationAuditEvent.id))) == 1


def test_idempotency_key_cannot_be_reused_for_another_contact(client: TestClient) -> None:
    assert start(client).status_code == 201
    response = client.post(
        PATH,
        json={"contact_wa_id": "15555550999"},
        headers={"Idempotency-Key": "verify-request-001"},
    )
    assert response.status_code == 409


def test_start_requires_valid_key_and_contact(client: TestClient) -> None:
    assert client.post(PATH, json={"contact_wa_id": WA_ID}).status_code == 422
    assert (
        client.post(
            PATH,
            json={"contact_wa_id": WA_ID},
            headers={"Idempotency-Key": "too-short"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            PATH,
            json={"contact_wa_id": "+15555550123"},
            headers={"Idempotency-Key": "verify-request-002"},
        ).status_code
        == 422
    )


def test_save_review_and_confirm_details(client: TestClient) -> None:
    request_id = start(client, request_id="cid-create-001").json()["request_id"]

    saved = client.patch(
        f"{PATH}/{request_id}/details",
        json=DETAILS,
        headers={"X-Request-ID": "cid-update-001"},
    )
    assert saved.status_code == 200
    assert saved.headers["cache-control"] == "no-store, private"
    assert saved.json()["version"] == 2
    assert saved.json()["full_name"] == "Karthik R"
    assert saved.json()["college_name"] == "ABC Medical College"

    reviewed = client.get(f"{PATH}/{request_id}")
    assert reviewed.status_code == 200
    assert reviewed.json() == saved.json()

    confirmed = client.post(
        f"{PATH}/{request_id}/confirm-details",
        json={"expected_version": 2},
        headers={"X-Request-ID": "cid-confirm-001"},
    )
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["state"] == VerificationState.AWAITING_DEGREE_CERTIFICATE.value
    assert body["version"] == 3
    assert body["confirmed_at"] is not None

    duplicate = client.post(
        f"{PATH}/{request_id}/confirm-details", json={"expected_version": 1}
    )
    assert duplicate.status_code == 200
    assert duplicate.json() == body

    assert run_once(PollingQueue(get_session_factory()), batch_size=10) == 3

    with session_scope() as session:
        assert session.scalar(select(func.count(QueueRow.id))) == 0
        audit_events = session.scalars(
            select(VerificationAuditEvent).order_by(VerificationAuditEvent.id)
        ).all()
        assert [event.event_type for event in audit_events] == [
            "verification_request_created",
            "verification_details_updated",
            "verification_details_confirmed",
        ]
        assert [event.correlation_id for event in audit_events] == [
            "cid-create-001",
            "cid-update-001",
            "cid-confirm-001",
        ]


def test_confirmation_requires_complete_details_and_preserves_state(client: TestClient) -> None:
    request_id = start(client).json()["request_id"]
    response = client.post(
        f"{PATH}/{request_id}/confirm-details", json={"expected_version": 1}
    )
    assert response.status_code == 409

    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["state"] == VerificationState.COLLECTING_DETAILS.value
    assert reviewed["version"] == 1


def test_stale_update_and_post_confirmation_edit_are_rejected(client: TestClient) -> None:
    request_id = start(client).json()["request_id"]
    assert client.patch(f"{PATH}/{request_id}/details", json=DETAILS).status_code == 200

    stale = client.patch(f"{PATH}/{request_id}/details", json=DETAILS)
    assert stale.status_code == 409
    assert stale.json()["detail"] == {
        "code": "version_conflict",
        "message": "version conflict: expected 1, current 2",
        "expected_version": 1,
        "current_version": 2,
    }

    assert (
        client.post(
            f"{PATH}/{request_id}/confirm-details", json={"expected_version": 2}
        ).status_code
        == 200
    )
    after_confirmation = client.patch(
        f"{PATH}/{request_id}/details", json={**DETAILS, "expected_version": 3}
    )
    assert after_confirmation.status_code == 409


def test_unknown_and_other_tenant_requests_are_not_exposed(client: TestClient) -> None:
    assert client.get(f"{PATH}/{uuid4()}").status_code == 404

    other_request_id = str(uuid4())
    with session_scope() as session:
        session.add(
            VerificationRequest(
                tenant_id="other",
                request_id=other_request_id,
                idempotency_key_hash="b" * 64,
                contact_wa_id="15555550888",
                state=VerificationState.COLLECTING_DETAILS.value,
                version=1,
            )
        )
    assert client.get(f"{PATH}/{other_request_id}").status_code == 404


def test_client_selected_state_is_rejected_on_every_command(client: TestClient) -> None:
    rejected_start = client.post(
        PATH,
        json={
            "contact_wa_id": WA_ID,
            "state": VerificationState.AWAITING_DEGREE_CERTIFICATE.value,
        },
        headers={"Idempotency-Key": "forbidden-state-start"},
    )
    assert rejected_start.status_code == 422

    request_id = start(client, key="forbidden-state-followup").json()["request_id"]
    assert (
        client.patch(
            f"{PATH}/{request_id}/details",
            json={**DETAILS, "state": VerificationState.AWAITING_DEGREE_CERTIFICATE.value},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{PATH}/{request_id}/confirm-details",
            json={
                "expected_version": 1,
                "state": VerificationState.AWAITING_DEGREE_CERTIFICATE.value,
            },
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("full_name", "1234"),
        ("full_name", "A\x00B"),
        ("registration_number", "<invalid>"),
        ("course", "<>"),
        ("passing_year", datetime.now(UTC).year + 1),
        ("college_name", "<>"),
    ],
)
def test_invalid_details_return_422_without_partial_write_or_event(
    client: TestClient, field: str, value: object
) -> None:
    request_id = start(client, key=f"invalid-details-{field}").json()["request_id"]
    response = client.patch(
        f"{PATH}/{request_id}/details",
        json={**DETAILS, field: value},
    )
    assert response.status_code == 422

    reviewed = client.get(f"{PATH}/{request_id}").json()
    assert reviewed["version"] == 1
    assert reviewed["full_name"] is None
    with session_scope() as session:
        assert session.scalar(select(func.count(QueueRow.id))) == 1
        assert session.scalar(select(func.count(VerificationAuditEvent.id))) == 1


@pytest.mark.parametrize(
    ("state", "confirmed_at"),
    [
        (VerificationState.AWAITING_DEGREE_CERTIFICATE.value, datetime.now(UTC)),
        (VerificationState.COLLECTING_DETAILS.value, datetime.now(UTC)),
    ],
)
def test_database_rejects_state_detail_invariant_violations(
    state: str, confirmed_at: datetime
) -> None:
    with pytest.raises(IntegrityError), session_scope() as session:
        session.add(
            VerificationRequest(
                tenant_id="default",
                request_id=str(uuid4()),
                idempotency_key_hash="c" * 64,
                contact_wa_id=WA_ID,
                state=state,
                version=1,
                confirmed_at=confirmed_at,
            )
        )
