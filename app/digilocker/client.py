"""DigiLocker Requester OAuth 2.0/OpenID Connect client."""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from core.config import Settings, get_settings


class DigiLockerClientError(Exception):
    """Base class for controlled DigiLocker provider failures."""


class DigiLockerConfigurationError(DigiLockerClientError):
    """Required partner configuration is unavailable or unsafe."""


class DigiLockerAPIError(DigiLockerClientError):
    def __init__(self, status_code: int, operation: str) -> None:
        self.status_code = status_code
        self.operation = operation
        super().__init__(f"DigiLocker {operation} failed with HTTP {status_code}")


@dataclass(frozen=True)
class DigiLockerIdentity:
    provider_subject: str


class DigiLockerClient:
    """Requester authorization client; tokens exist only during callback handling."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._http = httpx.Client(timeout=30.0, transport=transport)

    @staticmethod
    def _require_https(name: str, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise DigiLockerConfigurationError(
                f"DigiLocker {name} must be a configured HTTPS URL"
            )
        return value

    def _require_common_configuration(self) -> None:
        if not self._settings.digilocker_client_id:
            raise DigiLockerConfigurationError("DigiLocker client ID is not configured")
        self._require_https("redirect URI", self._settings.digilocker_redirect_uri)

    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        self._require_common_configuration()
        authorize_url = self._require_https(
            "authorization endpoint", self._settings.digilocker_authorize_url
        )
        return str(
            httpx.URL(
                authorize_url,
                params={
                    "response_type": "code",
                    "client_id": self._settings.digilocker_client_id,
                    "redirect_uri": self._settings.digilocker_redirect_uri,
                    "state": state,
                    "code_challenge": code_challenge,
                    "code_challenge_method": "S256",
                    "scope": self._settings.digilocker_scope,
                },
            )
        )

    def exchange_code(self, code: str, code_verifier: str) -> DigiLockerIdentity:
        self._require_common_configuration()
        if not self._settings.digilocker_client_secret:
            raise DigiLockerConfigurationError("DigiLocker client secret is not configured")
        token_url = self._require_https(
            "token endpoint", self._settings.digilocker_token_url
        )
        userinfo_url = self._require_https(
            "user-info endpoint", self._settings.digilocker_userinfo_url
        )

        try:
            token_response = self._http.post(
                token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self._settings.digilocker_redirect_uri,
                    "code_verifier": code_verifier,
                },
                auth=(
                    self._settings.digilocker_client_id,
                    self._settings.digilocker_client_secret,
                ),
                headers={"Accept": "application/json"},
            )
            if not token_response.is_success:
                raise DigiLockerAPIError(token_response.status_code, "token exchange")
            token_payload: dict[str, Any] = token_response.json()
            access_token = token_payload.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise DigiLockerClientError("DigiLocker token response omitted access_token")

            user_response = self._http.get(
                userinfo_url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
            )
            if not user_response.is_success:
                raise DigiLockerAPIError(user_response.status_code, "user-info request")
            user_payload: dict[str, Any] = user_response.json()
        except httpx.RequestError as exc:
            raise DigiLockerClientError("DigiLocker request failed") from exc
        except (ValueError, TypeError) as exc:
            raise DigiLockerClientError("DigiLocker returned an invalid response") from exc

        provider_subject = user_payload.get("sub") or user_payload.get("digilockerid")
        if not isinstance(provider_subject, str) or not provider_subject.strip():
            raise DigiLockerClientError("DigiLocker user-info omitted a subject")
        return DigiLockerIdentity(provider_subject=provider_subject.strip())

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "DigiLockerClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
