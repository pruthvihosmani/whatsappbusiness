import json

import httpx
import pytest

from app.aisensy.client import (
    AiSensyClient,
    AiSensyClientError,
    AiSensyConfigurationError,
)
from core.config import Settings

pytestmark = pytest.mark.unit


def test_get_media_downloads_binary_with_project_password() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            content=b"certificate-bytes",
            headers={"content-type": "application/pdf", "content-length": "17"},
        )

    settings = Settings(
        aisensy_project_api_password="project-password",
        aisensy_api_base_url="https://apis.aisensy.test/project-apis/v1",
    )
    with AiSensyClient(settings=settings, transport=httpx.MockTransport(handler)) as client:
        media = client.get_media("project-test-1", "media-test-1")

    assert media.content == b"certificate-bytes"
    assert media.content_type == "application/pdf"
    assert media.content_length == 17
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/project-apis/v1/project/project-test-1/get-media"
    assert request.headers["x-aisensy-project-api-pwd"] == "project-password"
    assert json.loads(request.content) == {
        "id": "media-test-1",
        "responseType": "arraybuffer",
    }


def test_get_media_fails_closed_without_project_password() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=b"must-not-be-used")

    settings = Settings(
        aisensy_project_api_password="",
        aisensy_api_base_url="https://apis.aisensy.test/project-apis/v1",
    )
    with (
        AiSensyClient(settings=settings, transport=httpx.MockTransport(handler)) as client,
        pytest.raises(AiSensyConfigurationError, match="AISENSY_PROJECT_API_PASSWORD"),
    ):
        client.get_media("project-test-1", "media-test-1")

    assert requests == []


def test_get_media_wraps_network_failure_as_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("provider unavailable", request=request)

    settings = Settings(
        aisensy_project_api_password="project-password",
        aisensy_api_base_url="https://apis.aisensy.test/project-apis/v1",
    )
    with (
        AiSensyClient(settings=settings, transport=httpx.MockTransport(handler)) as client,
        pytest.raises(AiSensyClientError, match="request failed"),
    ):
        client.get_media("project-test-1", "media-test-1")
