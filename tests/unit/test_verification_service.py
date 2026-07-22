"""Pure verification workflow rules and request validation."""

import pytest
from pydantic import ValidationError

from app.verification.models import VerificationRequest, VerificationState
from app.verification.router import ApplicantDetailsIn, StartVerificationIn
from app.verification.service import (
    ApplicantDetails,
    IncompleteDetailsError,
    StateConflictError,
    VerificationValidationError,
    VersionConflictError,
    ensure_details_confirmable,
)

pytestmark = pytest.mark.unit


def request_with_details() -> VerificationRequest:
    return VerificationRequest(
        request_id="123e4567-e89b-12d3-a456-426614174000",
        idempotency_key_hash="a" * 64,
        contact_wa_id="15555550123",
        state=VerificationState.COLLECTING_DETAILS.value,
        version=2,
        full_name="Karthik R",
        registration_number="12MB1234",
        course="MBBS",
        passing_year=2022,
        college_name="ABC Medical College",
    )


def test_complete_current_version_can_be_confirmed() -> None:
    request = request_with_details()
    assert ensure_details_confirmable(request, expected_version=2)


def test_incomplete_details_cannot_be_confirmed() -> None:
    request = request_with_details()
    request.college_name = None
    with pytest.raises(IncompleteDetailsError):
        ensure_details_confirmable(request, expected_version=2)


def test_stale_version_cannot_be_confirmed() -> None:
    with pytest.raises(VersionConflictError):
        ensure_details_confirmable(request_with_details(), expected_version=1)


def test_already_confirmed_is_an_idempotent_no_op_even_with_stale_version() -> None:
    request = request_with_details()
    request.state = VerificationState.AWAITING_DEGREE_CERTIFICATE.value
    assert not ensure_details_confirmable(request, expected_version=1)


def test_unknown_state_fails_closed() -> None:
    request = request_with_details()
    request.state = "submitted"
    with pytest.raises(StateConflictError):
        ensure_details_confirmable(request, expected_version=2)


def test_input_normalization_and_validation() -> None:
    details = ApplicantDetailsIn(
        expected_version=1,
        full_name="  Karthik   R ",
        registration_number=" 12MB1234 ",
        course=" MBBS ",
        passing_year=2022,
        college_name=" ABC   Medical College ",
    )
    assert details.full_name == "Karthik R"
    assert details.college_name == "ABC Medical College"

    with pytest.raises(ValidationError):
        StartVerificationIn(contact_wa_id="+15555550123")
    with pytest.raises(ValidationError):
        ApplicantDetailsIn(
            expected_version=1,
            full_name="Karthik R",
            registration_number="<invalid>",
            course="MBBS",
            passing_year=2022,
            college_name="ABC Medical College",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("full_name", "1234"),
        ("full_name", "A\x00B"),
        ("registration_number", "<invalid>"),
        ("course", "<>"),
        ("college_name", "<>"),
        ("passing_year", 9999),
    ],
)
def test_domain_details_reject_invalid_direct_call(field: str, value: object) -> None:
    values: dict[str, object] = {
        "full_name": "Karthik R",
        "registration_number": "12MB1234",
        "course": "MBBS",
        "passing_year": 2022,
        "college_name": "ABC Medical College",
    }
    values[field] = value
    with pytest.raises(VerificationValidationError):
        ApplicantDetails(**values)  # type: ignore[arg-type]
