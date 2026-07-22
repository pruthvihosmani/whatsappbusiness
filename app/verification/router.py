"""Versioned API used by the WhatsApp/AiSensy conversation layer."""

from datetime import UTC, datetime
from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from sqlalchemy.orm import Session

from app.events import DEFAULT_TENANT_ID
from app.verification.models import VerificationRequest, VerificationState
from app.verification.service import (
    ApplicantDetails,
    VerificationConflictError,
    VerificationNotFoundError,
    VerificationValidationError,
    VersionConflictError,
    confirm_details,
    create_request,
    get_request,
    normalize_applicant_text,
    save_details,
    validate_contact_wa_id,
    validate_passing_year,
    validate_registration_number,
)
from core.db import get_db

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
    created_at: datetime
    updated_at: datetime

    @field_validator("confirmed_at", "created_at", "updated_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None


def _raise_http(exc: Exception) -> NoReturn:
    if isinstance(exc, VerificationNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, VerificationValidationError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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


def _set_private_response_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"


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
