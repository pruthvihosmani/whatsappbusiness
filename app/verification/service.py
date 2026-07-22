"""Transactional domain operations for the verification workflow."""

import hashlib
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.archive.models import utcnow
from app.events import DomainEvent, EventType, publish
from app.verification.models import (
    VerificationAuditEvent,
    VerificationRequest,
    VerificationState,
)
from core.logging import correlation_id_var, new_correlation_id

WA_ID_PATTERN = re.compile(r"^[1-9][0-9]{6,14}$")
REGISTRATION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /._-]{2,63}$")
IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{16,128}$")


class VerificationError(Exception):
    """Base class for expected workflow errors."""


class VerificationNotFoundError(VerificationError):
    code = "verification_request_not_found"


class VerificationValidationError(VerificationError, ValueError):
    code = "verification_validation_error"


class VerificationConflictError(VerificationError):
    code = "verification_conflict"


class IdempotencyConflictError(VerificationConflictError):
    code = "idempotency_key_reused"


class VersionConflictError(VerificationConflictError):
    code = "version_conflict"

    def __init__(self, *, expected_version: int, current_version: int) -> None:
        self.expected_version = expected_version
        self.current_version = current_version
        super().__init__(
            f"version conflict: expected {expected_version}, current {current_version}"
        )


class StateConflictError(VerificationConflictError):
    code = "invalid_verification_state"


class IncompleteDetailsError(VerificationConflictError):
    code = "incomplete_applicant_details"


def validate_contact_wa_id(value: str) -> str:
    if not WA_ID_PATTERN.fullmatch(value):
        raise VerificationValidationError(
            "contact_wa_id must be 7-15 digits in international format"
        )
    return value


def validate_idempotency_key(value: str) -> str:
    if not IDEMPOTENCY_KEY_PATTERN.fullmatch(value):
        raise VerificationValidationError(
            "Idempotency-Key must be 16-128 ASCII letters, digits, '.', '_', ':', or '-'"
        )
    return value


def normalize_applicant_text(
    value: str, *, field_name: str, min_length: int, max_length: int, punctuation: str
) -> str:
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise VerificationValidationError(f"{field_name} contains control characters")
    normalized = " ".join(value.strip().split())
    if not min_length <= len(normalized) <= max_length:
        raise VerificationValidationError(
            f"{field_name} must be {min_length}-{max_length} characters"
        )
    if not any(character.isalpha() for character in normalized):
        raise VerificationValidationError(f"{field_name} must contain a letter")
    if any(
        not (character.isalnum() or character == " " or character in punctuation)
        for character in normalized
    ):
        raise VerificationValidationError(f"{field_name} contains unsupported characters")
    return normalized


def validate_registration_number(value: str) -> str:
    normalized = " ".join(value.strip().split())
    if not REGISTRATION_PATTERN.fullmatch(normalized):
        raise VerificationValidationError(
            "registration_number contains unsupported characters"
        )
    return normalized


def validate_passing_year(value: int) -> int:
    current_year = datetime.now(UTC).year
    if not 1950 <= value <= current_year:
        raise VerificationValidationError(
            f"passing_year must be between 1950 and {current_year}"
        )
    return value


def _validate_tenant_id(value: str) -> str:
    if not value.strip() or len(value) > 64:
        raise VerificationValidationError("tenant_id must be 1-64 non-blank characters")
    return value


@dataclass(frozen=True)
class ApplicantDetails:
    full_name: str
    registration_number: str
    course: str
    passing_year: int
    college_name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "full_name",
            normalize_applicant_text(
                self.full_name,
                field_name="full_name",
                min_length=2,
                max_length=200,
                punctuation=" .'-",
            ),
        )
        object.__setattr__(
            self, "registration_number", validate_registration_number(self.registration_number)
        )
        object.__setattr__(
            self,
            "course",
            normalize_applicant_text(
                self.course,
                field_name="course",
                min_length=2,
                max_length=100,
                punctuation=" .,&'()/-+",
            ),
        )
        object.__setattr__(self, "passing_year", validate_passing_year(self.passing_year))
        object.__setattr__(
            self,
            "college_name",
            normalize_applicant_text(
                self.college_name,
                field_name="college_name",
                min_length=2,
                max_length=256,
                punctuation=" .,&'()/-+",
            ),
        )


def _current_correlation_id() -> str:
    correlation_id = correlation_id_var.get()
    if not correlation_id or correlation_id == "-":
        return new_correlation_id()
    return correlation_id[:128]


def _publish_lifecycle_event(
    session: Session, request: VerificationRequest, event_type: EventType
) -> None:
    event = DomainEvent(
        event_type=event_type,
        tenant_id=request.tenant_id,
        correlation_id=_current_correlation_id(),
        payload=_event_payload(request),
    )
    publish(session, event)
    session.add(
        VerificationAuditEvent(
            tenant_id=request.tenant_id,
            event_id=event.event_id,
            request_id=request.request_id,
            event_type=event.event_type.value,
            state=request.state,
            version=request.version,
            correlation_id=event.correlation_id,
            occurred_at=event.occurred_at,
        )
    )


def _idempotency_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _event_payload(request: VerificationRequest) -> dict[str, object]:
    return {
        "request_id": request.request_id,
        "contact_wa_id": request.contact_wa_id,
        "state": request.state,
        "version": request.version,
    }


def create_request(
    session: Session,
    *,
    tenant_id: str,
    contact_wa_id: str,
    idempotency_key: str,
) -> tuple[VerificationRequest, bool]:
    """Create one draft per tenant/idempotency key; return (row, created)."""
    _validate_tenant_id(tenant_id)
    validate_contact_wa_id(contact_wa_id)
    validate_idempotency_key(idempotency_key)
    key_hash = _idempotency_hash(idempotency_key)
    now = utcnow()
    inserted_id = session.execute(
        pg_insert(VerificationRequest)
        .values(
            tenant_id=tenant_id,
            request_id=str(uuid.uuid4()),
            idempotency_key_hash=key_hash,
            contact_wa_id=contact_wa_id,
            state=VerificationState.COLLECTING_DETAILS.value,
            version=1,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_verification_requests_tenant_idempotency")
        .returning(VerificationRequest.id)
    ).scalar_one_or_none()

    if inserted_id is not None:
        request = session.get(VerificationRequest, inserted_id)
        assert request is not None
        _publish_lifecycle_event(session, request, EventType.VERIFICATION_REQUEST_CREATED)
        return request, True

    request = session.scalar(
        select(VerificationRequest).where(
            VerificationRequest.tenant_id == tenant_id,
            VerificationRequest.idempotency_key_hash == key_hash,
        )
    )
    assert request is not None
    if request.contact_wa_id != contact_wa_id:
        raise IdempotencyConflictError("idempotency key was already used for another contact")
    return request, False


def get_request(session: Session, *, tenant_id: str, request_id: str) -> VerificationRequest:
    request = session.scalar(
        select(VerificationRequest).where(
            VerificationRequest.tenant_id == tenant_id,
            VerificationRequest.request_id == request_id,
        )
    )
    if request is None:
        raise VerificationNotFoundError("verification request not found")
    return request


def _get_request_for_update(
    session: Session, *, tenant_id: str, request_id: str
) -> VerificationRequest:
    request = session.scalar(
        select(VerificationRequest)
        .where(
            VerificationRequest.tenant_id == tenant_id,
            VerificationRequest.request_id == request_id,
        )
        .with_for_update()
    )
    if request is None:
        raise VerificationNotFoundError("verification request not found")
    return request


def _require_version(request: VerificationRequest, expected_version: int) -> None:
    if request.version != expected_version:
        raise VersionConflictError(
            expected_version=expected_version, current_version=request.version
        )


def ensure_details_confirmable(
    request: VerificationRequest, *, expected_version: int
) -> bool:
    """Validate confirmation; False means it was already confirmed."""
    if request.state == VerificationState.AWAITING_DEGREE_CERTIFICATE.value:
        return False
    if request.state != VerificationState.COLLECTING_DETAILS.value:
        raise StateConflictError(f"details cannot be confirmed while state is {request.state}")
    _require_version(request, expected_version)
    if not request.has_complete_details:
        raise IncompleteDetailsError("all applicant details are required before confirmation")
    return True


def save_details(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    details: ApplicantDetails,
) -> VerificationRequest:
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state != VerificationState.COLLECTING_DETAILS.value:
        raise StateConflictError(f"details cannot be changed while state is {request.state}")
    _require_version(request, expected_version)

    request.full_name = details.full_name
    request.registration_number = details.registration_number
    request.course = details.course
    request.passing_year = details.passing_year
    request.college_name = details.college_name
    request.version += 1
    request.updated_at = utcnow()
    _publish_lifecycle_event(session, request, EventType.VERIFICATION_DETAILS_UPDATED)
    return request


def confirm_details(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
) -> tuple[VerificationRequest, bool]:
    """Confirm details; repeated confirmation is an event-free no-op."""
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if not ensure_details_confirmable(request, expected_version=expected_version):
        return request, False

    request.state = VerificationState.AWAITING_DEGREE_CERTIFICATE.value
    request.version += 1
    request.confirmed_at = utcnow()
    request.updated_at = request.confirmed_at
    _publish_lifecycle_event(session, request, EventType.VERIFICATION_DETAILS_CONFIRMED)
    return request, True
