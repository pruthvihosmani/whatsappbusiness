"""Transactional domain operations for the verification workflow."""

import base64
import hashlib
import hmac
import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.aisensy.client import MediaDownload
from app.archive.models import utcnow
from app.archive.storage import Storage
from app.digilocker.client import DigiLockerIdentity
from app.events import DomainEvent, EventType, publish
from app.verification.models import (
    VerificationAuditEvent,
    VerificationDocument,
    VerificationEmailChallenge,
    VerificationIdentitySession,
    VerificationRequest,
    VerificationState,
    VerificationStatusEvent,
)
from core.logging import correlation_id_var, new_correlation_id

WA_ID_PATTERN = re.compile(r"^[1-9][0-9]{6,14}$")
REGISTRATION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /._-]{2,63}$")
IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{16,128}$")
PROVIDER_MEDIA_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
MAX_VERIFICATION_DOCUMENT_BYTES = 10 * 1024 * 1024

DOCUMENT_MIME_EXTENSIONS = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


class ProjectMediaClient(Protocol):
    def get_media(self, project_id: str, media_id: str) -> MediaDownload: ...


class IdentityProviderClient(Protocol):
    def authorization_url(self, *, state: str, code_challenge: str) -> str: ...

    def exchange_code(self, code: str, code_verifier: str) -> DigiLockerIdentity: ...


class EmailSender(Protocol):
    def send_verification_code(
        self, *, recipient: str, code: str, expires_minutes: int
    ) -> None: ...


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


class DocumentConflictError(VerificationConflictError):
    code = "verification_document_conflict"


class IdentitySessionError(VerificationConflictError):
    code = "verification_identity_session_invalid"


class EmailChallengeError(VerificationConflictError):
    code = "verification_email_challenge_invalid"


class StatusTransitionError(VerificationConflictError):
    code = "verification_status_transition_invalid"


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
    session: Session,
    request: VerificationRequest,
    event_type: EventType,
    *,
    extra_payload: dict[str, object] | None = None,
) -> None:
    payload = _event_payload(request)
    if extra_payload:
        payload.update(extra_payload)
    event = DomainEvent(
        event_type=event_type,
        tenant_id=request.tenant_id,
        correlation_id=_current_correlation_id(),
        payload=payload,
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
    if request.state in {
        VerificationState.AWAITING_DEGREE_CERTIFICATE.value,
        VerificationState.AWAITING_IDENTITY_VERIFICATION.value,
    }:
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


def _validated_document_type(media: MediaDownload, *, label: str) -> tuple[str, str]:
    if not media.content:
        raise VerificationValidationError(f"{label} is empty")
    if media.content_length != len(media.content):
        raise VerificationValidationError(f"{label} length does not match its payload")
    if len(media.content) > MAX_VERIFICATION_DOCUMENT_BYTES:
        raise VerificationValidationError(f"{label} exceeds the 10 MiB limit")

    detected_mime: str | None = None
    if media.content.startswith(b"%PDF-"):
        detected_mime = "application/pdf"
    elif media.content.startswith(b"\xff\xd8\xff"):
        detected_mime = "image/jpeg"
    elif media.content.startswith(b"\x89PNG\r\n\x1a\n"):
        detected_mime = "image/png"
    if detected_mime is None:
        raise VerificationValidationError(f"{label} is not a valid PDF, JPEG, or PNG")

    declared_mime = (media.content_type or "").split(";", 1)[0].strip().lower()
    if declared_mime == "image/jpg":
        declared_mime = "image/jpeg"
    if declared_mime not in {"", "application/octet-stream", detected_mime}:
        raise VerificationValidationError(
            f"{label} content does not match its declared MIME type"
        )
    return detected_mime, DOCUMENT_MIME_EXTENSIONS[detected_mime]


def _add_status_event(
    session: Session,
    *,
    request: VerificationRequest,
    previous_state: str,
    current_state: str,
    reason_code: str | None,
    created_at: datetime,
) -> None:
    session.add(
        VerificationStatusEvent(
            tenant_id=request.tenant_id,
            status_event_id=str(uuid.uuid4()),
            request_id=request.request_id,
            previous_state=previous_state,
            current_state=current_state,
            reason_code=reason_code,
            correlation_id=_current_correlation_id(),
            created_at=created_at,
        )
    )


def _attach_document(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    project_id: str,
    provider_media_id: str,
    media_client: ProjectMediaClient,
    storage: Storage,
    document_type: str,
    label: str,
    required_state: VerificationState,
    next_state: VerificationState,
    event_type: EventType,
) -> tuple[VerificationRequest, VerificationDocument, bool]:
    if not PROVIDER_MEDIA_ID_PATTERN.fullmatch(provider_media_id):
        raise VerificationValidationError("provider_media_id contains unsupported characters")
    if not project_id.strip():
        raise VerificationValidationError("AISENSY_PROJECT_ID is not configured")

    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    is_clarification = (
        document_type == "degree_certificate"
        and request.state == VerificationState.CLARIFICATION_REQUIRED.value
    )
    existing = session.scalar(
        select(VerificationDocument).where(
            VerificationDocument.tenant_id == tenant_id,
            VerificationDocument.source_provider == "aisensy",
            VerificationDocument.source_media_id == provider_media_id,
        )
    )
    if existing is not None:
        if is_clarification:
            raise DocumentConflictError(
                "clarification requires a new degree-certificate media ID"
            )
        if existing.request_id != request.request_id or existing.document_type != document_type:
            raise DocumentConflictError("AiSensy media was already attached to another request")
        return request, existing, False

    if request.state != required_state.value and not is_clarification:
        raise StateConflictError(
            f"{label} cannot be attached while state is {request.state}"
        )
    _require_version(request, expected_version)

    current_document: VerificationDocument | None = None
    revision = 1
    if is_clarification:
        current_document = session.scalar(
            select(VerificationDocument)
            .where(
                VerificationDocument.request_id == request.request_id,
                VerificationDocument.document_type == "degree_certificate",
                VerificationDocument.superseded_at.is_(None),
            )
            .with_for_update()
        )
        if current_document is None:
            raise DocumentConflictError("current degree certificate was not found")
        revision = current_document.revision + 1

    media = media_client.get_media(project_id, provider_media_id)
    mime_type, extension = _validated_document_type(media, label=label)
    digest = hashlib.sha256(media.content).hexdigest()
    document_id = str(uuid.uuid4())
    storage_key = (
        f"{tenant_id}/verification/{request.request_id}/"
        f"{document_type}/{digest}{extension}"
    )
    now = utcnow()
    document = VerificationDocument(
        tenant_id=tenant_id,
        document_id=document_id,
        request_id=request.request_id,
        document_type=document_type,
        source_provider="aisensy",
        source_media_id=provider_media_id,
        mime_type=mime_type,
        file_size=len(media.content),
        sha256=digest,
        storage_key=storage_key,
        revision=revision,
        created_at=now,
    )
    session.add(document)
    previous_state = request.state
    if is_clarification:
        assert current_document is not None
        current_document.superseded_at = now
        request.state = VerificationState.UNDER_REVIEW.value
        request.clarification_reason = None
        event_type = EventType.VERIFICATION_CLARIFICATION_DOCUMENT_ATTACHED
        _add_status_event(
            session,
            request=request,
            previous_state=previous_state,
            current_state=request.state,
            reason_code="document_reuploaded",
            created_at=now,
        )
    else:
        request.state = next_state.value
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        event_type,
        extra_payload={
            "document_id": document.document_id,
            "document_type": document.document_type,
            "source_provider": document.source_provider,
            "source_media_id": document.source_media_id,
        },
    )
    try:
        storage.save(storage_key, media.content)
    except Exception:
        storage.delete(storage_key)
        raise
    return request, document, True


def attach_degree_certificate(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    project_id: str,
    provider_media_id: str,
    media_client: ProjectMediaClient,
    storage: Storage,
) -> tuple[VerificationRequest, VerificationDocument, bool]:
    """Persist an AiSensy degree certificate and advance the workflow once."""
    return _attach_document(
        session,
        tenant_id=tenant_id,
        request_id=request_id,
        expected_version=expected_version,
        project_id=project_id,
        provider_media_id=provider_media_id,
        media_client=media_client,
        storage=storage,
        document_type="degree_certificate",
        label="degree certificate",
        required_state=VerificationState.AWAITING_DEGREE_CERTIFICATE,
        next_state=VerificationState.AWAITING_IDENTITY_VERIFICATION,
        event_type=EventType.VERIFICATION_DOCUMENT_ATTACHED,
    )


def attach_payment_proof(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    project_id: str,
    provider_media_id: str,
    media_client: ProjectMediaClient,
    storage: Storage,
) -> tuple[VerificationRequest, VerificationDocument, bool]:
    """Persist an AiSensy payment proof and advance to final review."""
    return _attach_document(
        session,
        tenant_id=tenant_id,
        request_id=request_id,
        expected_version=expected_version,
        project_id=project_id,
        provider_media_id=provider_media_id,
        media_client=media_client,
        storage=storage,
        document_type="payment_proof",
        label="payment proof",
        required_state=VerificationState.AWAITING_PAYMENT_PROOF,
        next_state=VerificationState.AWAITING_REVIEW_CONFIRMATION,
        event_type=EventType.VERIFICATION_PAYMENT_PROOF_ATTACHED,
    )


@dataclass(frozen=True)
class IdentityAuthorization:
    request: VerificationRequest
    identity_session: VerificationIdentitySession
    authorization_url: str


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def start_identity_authorization(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    identity_client: IdentityProviderClient,
) -> IdentityAuthorization:
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state != VerificationState.AWAITING_IDENTITY_VERIFICATION.value:
        raise StateConflictError(
            f"identity verification cannot start while state is {request.state}"
        )
    _require_version(request, expected_version)

    raw_state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    authorization_url = identity_client.authorization_url(
        state=raw_state,
        code_challenge=_pkce_challenge(code_verifier),
    )
    now = utcnow()
    for previous in session.scalars(
        select(VerificationIdentitySession)
        .where(
            VerificationIdentitySession.tenant_id == tenant_id,
            VerificationIdentitySession.request_id == request.request_id,
            VerificationIdentitySession.consumed_at.is_(None),
        )
        .with_for_update()
    ):
        previous.consumed_at = now
        previous.code_verifier = None

    identity_session = VerificationIdentitySession(
        tenant_id=tenant_id,
        session_id=str(uuid.uuid4()),
        request_id=request.request_id,
        provider="digilocker",
        state_hash=hashlib.sha256(raw_state.encode()).hexdigest(),
        code_verifier=code_verifier,
        expires_at=now + timedelta(minutes=10),
        created_at=now,
    )
    session.add(identity_session)
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_IDENTITY_STARTED,
        extra_payload={
            "identity_session_id": identity_session.session_id,
            "provider": identity_session.provider,
        },
    )
    return IdentityAuthorization(
        request=request,
        identity_session=identity_session,
        authorization_url=authorization_url,
    )


def complete_identity_authorization(
    session: Session,
    *,
    raw_state: str,
    code: str,
    identity_client: IdentityProviderClient,
) -> VerificationRequest:
    if not 16 <= len(raw_state) <= 256 or any(character.isspace() for character in raw_state):
        raise IdentitySessionError("DigiLocker state is invalid")
    if not code or len(code) > 2048 or any(character.isspace() for character in code):
        raise IdentitySessionError("DigiLocker authorization code is invalid")

    state_hash = hashlib.sha256(raw_state.encode()).hexdigest()
    identity_session = session.scalar(
        select(VerificationIdentitySession)
        .where(VerificationIdentitySession.state_hash == state_hash)
        .with_for_update()
    )
    if identity_session is None:
        raise IdentitySessionError("DigiLocker state is unknown")
    now = utcnow()
    if identity_session.consumed_at is not None:
        raise IdentitySessionError("DigiLocker state was already used")
    if identity_session.expires_at <= now:
        identity_session.consumed_at = now
        identity_session.code_verifier = None
        raise IdentitySessionError("DigiLocker state expired")
    if identity_session.code_verifier is None:
        raise IdentitySessionError("DigiLocker PKCE session is unavailable")

    request = _get_request_for_update(
        session,
        tenant_id=identity_session.tenant_id,
        request_id=identity_session.request_id,
    )
    if request.state != VerificationState.AWAITING_IDENTITY_VERIFICATION.value:
        raise StateConflictError(
            f"identity callback is not allowed while state is {request.state}"
        )

    identity = identity_client.exchange_code(code, identity_session.code_verifier)
    identity_session.consumed_at = now
    identity_session.code_verifier = None
    request.identity_provider = "digilocker"
    request.identity_subject_hash = hashlib.sha256(
        identity.provider_subject.encode()
    ).hexdigest()
    request.identity_verified_at = now
    request.state = VerificationState.AWAITING_EMAIL_VERIFICATION.value
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_IDENTITY_VERIFIED,
        extra_payload={
            "identity_session_id": identity_session.session_id,
            "provider": identity_session.provider,
        },
    )
    return request


def normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) > 320 or not EMAIL_PATTERN.fullmatch(normalized):
        raise VerificationValidationError("email must be a valid address")
    return normalized


def mask_email(value: str) -> str:
    local, domain = value.split("@", 1)
    if len(local) == 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}"
    return f"{masked_local}@{domain}"


def _email_code_hash(*, pepper: str, challenge_id: str, code: str) -> str:
    return hmac.new(
        pepper.encode(),
        f"{challenge_id}:{code}".encode(),
        hashlib.sha256,
    ).hexdigest()


@dataclass(frozen=True)
class EmailChallengeCreated:
    request: VerificationRequest
    challenge: VerificationEmailChallenge


@dataclass(frozen=True)
class EmailVerificationResult:
    request: VerificationRequest
    verified: bool
    error_code: str | None = None
    remaining_attempts: int | None = None


def start_email_challenge(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    email: str,
    otp_pepper: str,
    email_sender: EmailSender,
) -> EmailChallengeCreated:
    if len(otp_pepper) < 16:
        raise VerificationValidationError(
            "VERIFICATION_EMAIL_OTP_PEPPER must be configured with at least 16 characters"
        )
    normalized_email = normalize_email(email)
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state != VerificationState.AWAITING_EMAIL_VERIFICATION.value:
        raise StateConflictError(
            f"email verification cannot start while state is {request.state}"
        )
    _require_version(request, expected_version)

    challenge_id = str(uuid.uuid4())
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_minutes = 10
    email_sender.send_verification_code(
        recipient=normalized_email,
        code=code,
        expires_minutes=expires_minutes,
    )

    now = utcnow()
    for previous in session.scalars(
        select(VerificationEmailChallenge)
        .where(
            VerificationEmailChallenge.tenant_id == tenant_id,
            VerificationEmailChallenge.request_id == request.request_id,
            VerificationEmailChallenge.consumed_at.is_(None),
        )
        .with_for_update()
    ):
        previous.consumed_at = now

    challenge = VerificationEmailChallenge(
        tenant_id=tenant_id,
        challenge_id=challenge_id,
        request_id=request.request_id,
        email=normalized_email,
        code_hash=_email_code_hash(
            pepper=otp_pepper,
            challenge_id=challenge_id,
            code=code,
        ),
        attempts=0,
        max_attempts=5,
        expires_at=now + timedelta(minutes=expires_minutes),
        created_at=now,
    )
    session.add(challenge)
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_EMAIL_CHALLENGE_SENT,
        extra_payload={"challenge_id": challenge.challenge_id},
    )
    return EmailChallengeCreated(request=request, challenge=challenge)


def verify_email_challenge(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    challenge_id: str,
    expected_version: int,
    code: str,
    otp_pepper: str,
) -> EmailVerificationResult:
    if len(otp_pepper) < 16:
        raise VerificationValidationError(
            "VERIFICATION_EMAIL_OTP_PEPPER must be configured with at least 16 characters"
        )
    if not re.fullmatch(r"[0-9]{6}", code):
        raise VerificationValidationError("email code must be exactly six digits")

    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state != VerificationState.AWAITING_EMAIL_VERIFICATION.value:
        raise StateConflictError(
            f"email code cannot be verified while state is {request.state}"
        )
    _require_version(request, expected_version)
    challenge = session.scalar(
        select(VerificationEmailChallenge)
        .where(
            VerificationEmailChallenge.tenant_id == tenant_id,
            VerificationEmailChallenge.request_id == request.request_id,
            VerificationEmailChallenge.challenge_id == challenge_id,
        )
        .with_for_update()
    )
    if challenge is None:
        raise EmailChallengeError("email challenge was not found")
    if challenge.consumed_at is not None:
        raise EmailChallengeError("email challenge was already used")

    now = utcnow()
    if challenge.expires_at <= now:
        challenge.consumed_at = now
        return EmailVerificationResult(
            request=request,
            verified=False,
            error_code="verification_email_challenge_expired",
            remaining_attempts=0,
        )
    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = now
        return EmailVerificationResult(
            request=request,
            verified=False,
            error_code="verification_email_challenge_locked",
            remaining_attempts=0,
        )

    candidate_hash = _email_code_hash(
        pepper=otp_pepper,
        challenge_id=challenge.challenge_id,
        code=code,
    )
    if not hmac.compare_digest(candidate_hash, challenge.code_hash):
        challenge.attempts += 1
        remaining = challenge.max_attempts - challenge.attempts
        if remaining == 0:
            challenge.consumed_at = now
        return EmailVerificationResult(
            request=request,
            verified=False,
            error_code=(
                "verification_email_challenge_locked"
                if remaining == 0
                else "verification_email_code_invalid"
            ),
            remaining_attempts=remaining,
        )

    challenge.consumed_at = now
    request.verified_email = challenge.email
    request.email_verified_at = now
    request.state = VerificationState.AWAITING_PAYMENT_PROOF.value
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_EMAIL_VERIFIED,
        extra_payload={"challenge_id": challenge.challenge_id},
    )
    return EmailVerificationResult(request=request, verified=True)


def submit_verification(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
) -> tuple[VerificationRequest, bool]:
    """Confirm the final review and create an applicant tracking reference."""
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state == VerificationState.SUBMITTED.value:
        return request, False
    if request.state != VerificationState.AWAITING_REVIEW_CONFIRMATION.value:
        raise StateConflictError(
            f"verification cannot be submitted while state is {request.state}"
        )
    _require_version(request, expected_version)

    now = utcnow()
    request.reference_number = f"VRF-{now:%Y%m%d}-{uuid.uuid4().hex[:10].upper()}"
    request.submitted_at = now
    request.state = VerificationState.SUBMITTED.value
    request.version += 1
    request.updated_at = now
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_SUBMITTED,
        extra_payload={"reference_number": request.reference_number},
    )
    return request, True


CLARIFICATION_REASONS = {
    "document_unreadable",
    "document_mismatch",
    "additional_document_required",
    "payment_unverified",
}


def change_verification_status(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    expected_version: int,
    target_state: VerificationState,
    reason_code: str | None,
) -> tuple[VerificationRequest, bool]:
    """Apply a post-submission operator status transition."""
    allowed: dict[str, set[str]] = {
        VerificationState.SUBMITTED.value: {VerificationState.UNDER_REVIEW.value},
        VerificationState.UNDER_REVIEW.value: {
            VerificationState.CLARIFICATION_REQUIRED.value,
            VerificationState.VERIFIED_SUCCESSFULLY.value,
        },
    }
    request = _get_request_for_update(session, tenant_id=tenant_id, request_id=request_id)
    if request.state == target_state.value:
        return request, False
    if target_state.value not in allowed.get(request.state, set()):
        raise StatusTransitionError(
            f"cannot change verification status from {request.state} to {target_state.value}"
        )
    _require_version(request, expected_version)
    if target_state == VerificationState.CLARIFICATION_REQUIRED:
        if reason_code not in CLARIFICATION_REASONS:
            raise VerificationValidationError(
                "a supported reason_code is required for clarification"
            )
    elif reason_code is not None:
        raise VerificationValidationError(
            "reason_code is only accepted for clarification_required"
        )

    now = utcnow()
    previous_state = request.state
    request.state = target_state.value
    request.clarification_reason = reason_code
    request.version += 1
    request.updated_at = now
    _add_status_event(
        session,
        request=request,
        previous_state=previous_state,
        current_state=request.state,
        reason_code=reason_code,
        created_at=now,
    )
    _publish_lifecycle_event(
        session,
        request,
        EventType.VERIFICATION_STATUS_CHANGED,
        extra_payload={
            "previous_state": previous_state,
            "current_state": request.state,
            "reason_code": reason_code,
        },
    )
    return request, True
