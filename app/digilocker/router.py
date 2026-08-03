"""DigiLocker OAuth callback; DigiLocker redirects the applicant here."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.digilocker.client import (
    DigiLockerAPIError,
    DigiLockerClient,
    DigiLockerClientError,
    DigiLockerConfigurationError,
)
from app.digilocker.dependencies import get_digilocker_client
from app.verification.models import VerificationState
from app.verification.service import (
    IdentitySessionError,
    StateConflictError,
    complete_identity_authorization,
)
from core.db import get_db

router = APIRouter(prefix="/oauth/digilocker", tags=["digilocker"])


class IdentityCallbackOut(BaseModel):
    request_id: UUID
    verification_state: VerificationState
    request_version: int


@router.get("/callback", response_model=IdentityCallbackOut)
def digilocker_callback(
    state_value: Annotated[
        str,
        Query(alias="state", min_length=16, max_length=256),
    ],
    code: Annotated[str, Query(min_length=1, max_length=2048)],
    response: Response,
    session: Annotated[Session, Depends(get_db)],
    identity_client: Annotated[DigiLockerClient, Depends(get_digilocker_client)],
) -> IdentityCallbackOut:
    try:
        request = complete_identity_authorization(
            session,
            raw_state=state_value,
            code=code,
            identity_client=identity_client,
        )
        session.commit()
    except (IdentitySessionError, StateConflictError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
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

    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return IdentityCallbackOut(
        request_id=UUID(request.request_id),
        verification_state=VerificationState(request.state),
        request_version=request.version,
    )
