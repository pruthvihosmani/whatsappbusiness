"""Typed client for the AiSensy Project API endpoints used by this workflow."""

from dataclasses import dataclass

import httpx

from core.config import Settings, get_settings


class AiSensyClientError(Exception):
    """Base class for AiSensy client failures."""


class AiSensyConfigurationError(AiSensyClientError):
    """Required local AiSensy configuration is absent."""


class AiSensyAPIError(AiSensyClientError):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"AiSensy Project API error {status_code}: {detail}")


@dataclass(frozen=True)
class MediaDownload:
    media_id: str
    content: bytes
    content_type: str | None
    content_length: int


class AiSensyClient:
    """Small Project API surface; media IDs are supplied by a verified caller."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._http = httpx.Client(
            base_url=self._settings.aisensy_api_base_url.rstrip("/"),
            headers={
                "X-AiSensy-Project-API-Pwd": self._settings.aisensy_project_api_password,
                "Accept": "application/octet-stream",
            },
            timeout=30.0,
            transport=transport,
        )

    def get_media(self, project_id: str, media_id: str) -> MediaDownload:
        """Download Cloud API media through AiSensy's Project API."""
        if not self._settings.aisensy_project_api_password:
            raise AiSensyConfigurationError("AISENSY_PROJECT_API_PASSWORD is not configured")
        try:
            response = self._http.post(
                f"/project/{project_id}/get-media",
                json={"id": media_id, "responseType": "arraybuffer"},
            )
        except httpx.RequestError as exc:
            raise AiSensyClientError("AiSensy Project API request failed") from exc
        if not 200 <= response.status_code < 300:
            raise AiSensyAPIError(response.status_code, response.text)
        content_length = response.headers.get("content-length")
        return MediaDownload(
            media_id=media_id,
            content=response.content,
            content_type=response.headers.get("content-type"),
            content_length=(
                int(content_length) if content_length is not None else len(response.content)
            ),
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "AiSensyClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
