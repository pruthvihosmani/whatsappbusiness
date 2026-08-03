"""Versioned API used by the WhatsApp/AiSensy conversation layer."""

import logging
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from sqlalchemy.orm import Session

from app.aisensy.client import (
    AiSensyAPIError,
    AiSensyClient,
    AiSensyClientError,
    AiSensyConfigurationError,
)
from app.archive.storage import LocalStorage, Storage
from app.digilocker.client import (
    DigiLockerAPIError,
    DigiLockerClient,
    DigiLockerClientError,
    DigiLockerConfigurationError,
)
from app.digilocker.dependencies import get_digilocker_client
from app.email_delivery.client import (
    EmailConfigurationError,
    EmailDeliveryError,
    SMTPEmailSender,
)
from app.events import DEFAULT_TENANT_ID
from app.verification.models import (
    VerificationDocument,
    VerificationRequest,
    VerificationState,
)
from app.verification.service import (
    ApplicantDetails,
    EmailChallengeError,
    IdentitySessionError,
    VerificationConflictError,
    VerificationNotFoundError,
    VerificationValidationError,
    VersionConflictError,
    attach_degree_certificate,
    attach_payment_proof,
    change_verification_status,
    confirm_details,
    create_request,
    get_request,
    mask_email,
    normalize_applicant_text,
    save_details,
    start_email_challenge,
    start_identity_authorization,
    submit_verification,
    validate_contact_wa_id,
    validate_passing_year,
    validate_registration_number,
    verify_email_challenge,
)
from core.config import get_settings
from core.db import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/verification-requests", tags=["verification"])

DatabaseSession = Annotated[Session, Depends(get_db)]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=16,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]


def get_aisensy_client() -> Iterator[AiSensyClient]:
    with AiSensyClient() as client:
        yield client


def get_verification_document_storage() -> Storage:
    return LocalStorage()


def get_verification_email_sender() -> SMTPEmailSender:
    return SMTPEmailSender()


AiSensyClientDependency = Annotated[AiSensyClient, Depends(get_aisensy_client)]
DocumentStorageDependency = Annotated[
    Storage, Depends(get_verification_document_storage)
]
DigiLockerClientDependency = Annotated[
    DigiLockerClient, Depends(get_digilocker_client)
]
EmailSenderDependency = Annotated[
    SMTPEmailSender, Depends(get_verification_email_sender)
]


def require_verification_admin(
    admin_token: Annotated[
        str | None,
        Header(alias="X-Verification-Admin-Token"),
    ] = None,
) -> None:
    configured = get_settings().verification_admin_token
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "verification_admin_not_configured",
                "message": "verification administrator boundary is not configured",
            },
        )
    if admin_token is None or not secrets.compare_digest(admin_token, configured):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "verification_admin_forbidden",
                "message": "administrator authentication failed",
            },
        )


class StartVerificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_wa_id: str = Field(min_length=7, max_length=15)

    @field_validator("contact_wa_id")
    @classmethod
    def validate_contact_wa_id(cls, value: str) -> str:
        return validate_contact_wa_id(value)


class ApplicantDetailsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    full_name: str = Field(min_length=2, max_length=200)
    registration_number: str = Field(min_length=3, max_length=64)
    course: str = Field(min_length=2, max_length=100)
    passing_year: int = Field(ge=1950)
    college_name: str = Field(min_length=2, max_length=256)

    @field_validator("full_name", "registration_number", "course", "college_name", mode="before")
    @classmethod
    def normalize_text(cls, value: object, info: ValidationInfo) -> object:
        if not isinstance(value, str):
            return value
        assert info.field_name is not None
        field_rules = {
            "full_name": (2, 200, " .'-"),
            "registration_number": (3, 64, " /._-"),
            "course": (2, 100, " .,&'()/-+"),
            "college_name": (2, 256, " .,&'()/-+"),
        }
        if info.field_name == "registration_number":
            return " ".join(value.strip().split())
        minimum, maximum, punctuation = field_rules[info.field_name]
        return normalize_applicant_text(
            value,
            field_name=info.field_name,
            min_length=minimum,
            max_length=maximum,
            punctuation=punctuation,
        )

    @field_validator("registration_number")
    @classmethod
    def validate_registration_number(cls, value: str) -> str:
        return validate_registration_number(value)

    @field_validator("passing_year")
    @classmethod
    def validate_year(cls, value: int) -> int:
        return validate_passing_year(value)


class ConfirmDetailsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class DegreeCertificateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    provider_media_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
    )


class StartIdentityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class StartEmailChallengeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    email: str = Field(min_length=3, max_length=320)


class VerifyEmailChallengeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    code: str = Field(pattern=r"^[0-9]{6}$")


class SubmitVerificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    confirmed: Literal[True]


class ChangeStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status: VerificationState
    reason_code: str | None = Field(default=None, max_length=64)


class VerificationRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: UUID
    contact_wa_id: str
    state: VerificationState
    version: int
    full_name: str | None
    registration_number: str | None
    course: str | None
    passing_year: int | None
    college_name: str | None
    confirmed_at: datetime | None
    identity_verified_at: datetime | None
    email_verified_at: datetime | None
    reference_number: str | None
    submitted_at: datetime | None
    clarification_reason: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "confirmed_at",
        "identity_verified_at",
        "email_verified_at",
        "submitted_at",
        "created_at",
        "updated_at",
    )
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None


class VerificationDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    request_id: UUID
    document_type: str
    source_provider: str
    source_media_id: str
    mime_type: str
    file_size: int
    sha256: str
    revision: int
    verification_state: VerificationState
    request_version: int
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class IdentityAuthorizationOut(BaseModel):
    request_id: UUID
    authorization_url: str
    expires_at: datetime
    verification_state: VerificationState
    request_version: int

    @field_validator("expires_at")
    @classmethod
    def normalize_expires_at(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class EmailChallengeOut(BaseModel):
    challenge_id: UUID
    request_id: UUID
    masked_email: str
    expires_at: datetime
    request_version: int

    @field_validator("expires_at")
    @classmethod
    def normalize_email_expiry(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class EmailVerificationOut(BaseModel):
    request_id: UUID
    verification_state: VerificationState
    request_version: int
    email_verified_at: datetime

    @field_validator("email_verified_at")
    @classmethod
    def normalize_email_verified_at(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class SubmissionOut(BaseModel):
    request_id: UUID
    reference_number: str
    verification_state: VerificationState
    request_version: int
    submitted_at: datetime

    @field_validator("submitted_at")
    @classmethod
    def normalize_submitted_at(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class VerificationStatusOut(BaseModel):
    request_id: UUID
    reference_number: str
    verification_state: VerificationState
    request_version: int
    submitted_at: datetime
    updated_at: datetime
    clarification_reason: str | None
    next_action: str

    @field_validator("submitted_at", "updated_at")
    @classmethod
    def normalize_status_timestamps(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


def _raise_http(exc: Exception) -> NoReturn:
    if isinstance(exc, VerificationNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, VerificationValidationError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, VerificationConflictError):
        detail: dict[str, object] = {"code": exc.code, "message": str(exc)}
        if isinstance(exc, VersionConflictError):
            detail["expected_version"] = exc.expected_version
            detail["current_version"] = exc.current_version
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail) from exc
    raise exc


def _out(request: VerificationRequest) -> VerificationRequestOut:
    return VerificationRequestOut.model_validate(request)


def _document_out(
    request: VerificationRequest, document: VerificationDocument
) -> VerificationDocumentOut:
    return VerificationDocumentOut(
        document_id=UUID(document.document_id),
        request_id=UUID(document.request_id),
        document_type=document.document_type,
        source_provider=document.source_provider,
        source_media_id=document.source_media_id,
        mime_type=document.mime_type,
        file_size=document.file_size,
        sha256=document.sha256,
        revision=document.revision,
        verification_state=VerificationState(request.state),
        request_version=request.version,
        created_at=document.created_at,
    )


def _set_private_response_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"


def _discard_uncommitted_document(storage: Storage, storage_key: str | None) -> None:
    if storage_key is None:
        return
    try:
        storage.delete(storage_key)
    except Exception:
        logger.exception("failed to delete uncommitted verification document")


@router.post("", response_model=VerificationRequestOut, status_code=status.HTTP_201_CREATED)
def start_verification(
    payload: StartVerificationIn,
    response: Response,
    session: DatabaseSession,
    idempotency_key: IdempotencyKey,
) -> VerificationRequestOut:
    try:
        request, created = create_request(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            contact_wa_id=payload.contact_wa_id,
            idempotency_key=idempotency_key,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        _raise_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    _set_private_response_headers(response)
    return _out(request)


@router.get("/{request_id}", response_model=VerificationRequestOut)
def review_verification(
    request_id: UUID, response: Response, session: DatabaseSession
) -> VerificationRequestOut:
    try:
        request = get_request(
            session, tenant_id=DEFAULT_TENANT_ID, request_id=str(request_id)
        )
    except (VerificationNotFoundError, VerificationConflictError) as exc:
        _raise_http(exc)
    _set_private_response_headers(response)
    return _out(request)


@router.patch("/{request_id}/details", response_model=VerificationRequestOut)
def update_details(
    request_id: UUID,
    payload: ApplicantDetailsIn,
    response: Response,
    session: DatabaseSession,
) -> VerificationRequestOut:
    try:
        request = save_details(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            details=ApplicantDetails(
                full_name=payload.full_name,
                registration_number=payload.registration_number,
                course=payload.course,
                passing_year=payload.passing_year,
                college_name=payload.college_name,
            ),
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        _raise_http(exc)
    _set_private_response_headers(response)
    return _out(request)


@router.post("/{request_id}/confirm-details", response_model=VerificationRequestOut)
def confirm_verification_details(
    request_id: UUID,
    payload: ConfirmDetailsIn,
    response: Response,
    session: DatabaseSession,
) -> VerificationRequestOut:
    try:
        request, _transitioned = confirm_details(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
        )
        session.commit()
    except (VerificationNotFoundError, VerificationConflictError) as exc:
        _raise_http(exc)
    _set_private_response_headers(response)
    return _out(request)


@router.post(
    "/{request_id}/documents/degree-certificate",
    response_model=VerificationDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def upload_degree_certificate(
    request_id: UUID,
    payload: DegreeCertificateIn,
    response: Response,
    session: DatabaseSession,
    media_client: AiSensyClientDependency,
    storage: DocumentStorageDependency,
) -> VerificationDocumentOut:
    uncommitted_storage_key: str | None = None
    try:
        request, document, created = attach_degree_certificate(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            project_id=get_settings().aisensy_project_id,
            provider_media_id=payload.provider_media_id,
            media_client=media_client,
            storage=storage,
        )
        if created:
            uncommitted_storage_key = document.storage_key
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        _raise_http(exc)
    except AiSensyConfigurationError as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "aisensy_not_configured", "message": str(exc)},
        ) from exc
    except AiSensyAPIError as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "aisensy_api_error", "message": str(exc)},
        ) from exc
    except AiSensyClientError as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "aisensy_client_error", "message": str(exc)},
        ) from exc
    except Exception:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise
    if not created:
        response.status_code = status.HTTP_200_OK
    _set_private_response_headers(response)
    return _document_out(request, document)


@router.post(
    "/{request_id}/documents/payment-proof",
    response_model=VerificationDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def upload_payment_proof(
    request_id: UUID,
    payload: DegreeCertificateIn,
    response: Response,
    session: DatabaseSession,
    media_client: AiSensyClientDependency,
    storage: DocumentStorageDependency,
) -> VerificationDocumentOut:
    uncommitted_storage_key: str | None = None
    try:
        request, document, created = attach_payment_proof(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            project_id=get_settings().aisensy_project_id,
            provider_media_id=payload.provider_media_id,
            media_client=media_client,
            storage=storage,
        )
        if created:
            uncommitted_storage_key = document.storage_key
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        _raise_http(exc)
    except AiSensyConfigurationError as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "aisensy_not_configured", "message": str(exc)},
        ) from exc
    except (AiSensyAPIError, AiSensyClientError) as exc:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "aisensy_provider_error", "message": str(exc)},
        ) from exc
    except Exception:
        session.rollback()
        _discard_uncommitted_document(storage, uncommitted_storage_key)
        raise
    if not created:
        response.status_code = status.HTTP_200_OK
    _set_private_response_headers(response)
    return _document_out(request, document)


@router.post(
    "/{request_id}/identity/digilocker/start",
    response_model=IdentityAuthorizationOut,
    status_code=status.HTTP_201_CREATED,
)
def begin_digilocker_identity(
    request_id: UUID,
    payload: StartIdentityIn,
    response: Response,
    session: DatabaseSession,
    identity_client: DigiLockerClientDependency,
) -> IdentityAuthorizationOut:
    try:
        authorization = start_identity_authorization(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            identity_client=identity_client,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
        IdentitySessionError,
    ) as exc:
        session.rollback()
        _raise_http(exc)
    except DigiLockerConfigurationError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "digilocker_not_configured", "message": str(exc)},
        ) from exc
    except (DigiLockerAPIError, DigiLockerClientError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "digilocker_provider_error", "message": str(exc)},
        ) from exc
    _set_private_response_headers(response)
    return IdentityAuthorizationOut(
        request_id=UUID(authorization.request.request_id),
        authorization_url=authorization.authorization_url,
        expires_at=authorization.identity_session.expires_at,
        verification_state=VerificationState(authorization.request.state),
        request_version=authorization.request.version,
    )


@router.post(
    "/{request_id}/email/challenges",
    response_model=EmailChallengeOut,
    status_code=status.HTTP_201_CREATED,
)
def send_email_challenge(
    request_id: UUID,
    payload: StartEmailChallengeIn,
    response: Response,
    session: DatabaseSession,
    email_sender: EmailSenderDependency,
) -> EmailChallengeOut:
    try:
        created = start_email_challenge(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            email=payload.email,
            otp_pepper=get_settings().verification_email_otp_pepper,
            email_sender=email_sender,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        session.rollback()
        _raise_http(exc)
    except EmailConfigurationError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "email_not_configured", "message": str(exc)},
        ) from exc
    except EmailDeliveryError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "email_delivery_failed", "message": str(exc)},
        ) from exc
    _set_private_response_headers(response)
    return EmailChallengeOut(
        challenge_id=UUID(created.challenge.challenge_id),
        request_id=UUID(created.request.request_id),
        masked_email=mask_email(created.challenge.email),
        expires_at=created.challenge.expires_at,
        request_version=created.request.version,
    )


@router.post(
    "/{request_id}/email/challenges/{challenge_id}/verify",
    response_model=EmailVerificationOut,
)
def confirm_email_challenge(
    request_id: UUID,
    challenge_id: UUID,
    payload: VerifyEmailChallengeIn,
    response: Response,
    session: DatabaseSession,
) -> EmailVerificationOut:
    try:
        result = verify_email_challenge(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            challenge_id=str(challenge_id),
            expected_version=payload.expected_version,
            code=payload.code,
            otp_pepper=get_settings().verification_email_otp_pepper,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
        EmailChallengeError,
    ) as exc:
        session.rollback()
        _raise_http(exc)
    if not result.verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": result.error_code,
                "message": "email challenge could not be verified",
                "remaining_attempts": result.remaining_attempts,
            },
            headers={"Cache-Control": "no-store, private", "Pragma": "no-cache"},
        )
    assert result.request.email_verified_at is not None
    _set_private_response_headers(response)
    return EmailVerificationOut(
        request_id=UUID(result.request.request_id),
        verification_state=VerificationState(result.request.state),
        request_version=result.request.version,
        email_verified_at=result.request.email_verified_at,
    )


@router.post("/{request_id}/submit", response_model=SubmissionOut)
def submit_verification_request(
    request_id: UUID,
    payload: SubmitVerificationIn,
    response: Response,
    session: DatabaseSession,
) -> SubmissionOut:
    try:
        request, _created = submit_verification(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        session.rollback()
        _raise_http(exc)
    assert request.reference_number is not None
    assert request.submitted_at is not None
    _set_private_response_headers(response)
    return SubmissionOut(
        request_id=UUID(request.request_id),
        reference_number=request.reference_number,
        verification_state=VerificationState(request.state),
        request_version=request.version,
        submitted_at=request.submitted_at,
    )


def _status_out(request: VerificationRequest) -> VerificationStatusOut:
    assert request.reference_number is not None
    assert request.submitted_at is not None
    next_actions = {
        VerificationState.SUBMITTED.value: "await_university_review",
        VerificationState.UNDER_REVIEW.value: "await_university_result",
        VerificationState.CLARIFICATION_REQUIRED.value: "upload_new_degree_certificate",
        VerificationState.VERIFIED_SUCCESSFULLY.value: "completed",
    }
    return VerificationStatusOut(
        request_id=UUID(request.request_id),
        reference_number=request.reference_number,
        verification_state=VerificationState(request.state),
        request_version=request.version,
        submitted_at=request.submitted_at,
        updated_at=request.updated_at,
        clarification_reason=request.clarification_reason,
        next_action=next_actions[request.state],
    )


@router.get("/{request_id}/status", response_model=VerificationStatusOut)
def get_verification_status(
    request_id: UUID,
    response: Response,
    session: DatabaseSession,
) -> VerificationStatusOut:
    try:
        request = get_request(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
        )
    except VerificationNotFoundError as exc:
        _raise_http(exc)
    if request.state not in {
        VerificationState.SUBMITTED.value,
        VerificationState.UNDER_REVIEW.value,
        VerificationState.CLARIFICATION_REQUIRED.value,
        VerificationState.VERIFIED_SUCCESSFULLY.value,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "verification_not_submitted",
                "message": "status tracking is available after submission",
            },
        )
    _set_private_response_headers(response)
    return _status_out(request)


@router.post(
    "/{request_id}/status",
    response_model=VerificationStatusOut,
    dependencies=[Depends(require_verification_admin)],
)
def update_verification_status(
    request_id: UUID,
    payload: ChangeStatusIn,
    response: Response,
    session: DatabaseSession,
) -> VerificationStatusOut:
    try:
        request, _changed = change_verification_status(
            session,
            tenant_id=DEFAULT_TENANT_ID,
            request_id=str(request_id),
            expected_version=payload.expected_version,
            target_state=payload.status,
            reason_code=payload.reason_code,
        )
        session.commit()
    except (
        VerificationNotFoundError,
        VerificationValidationError,
        VerificationConflictError,
    ) as exc:
        session.rollback()
        _raise_http(exc)
    _set_private_response_headers(response)
    return _status_out(request)
