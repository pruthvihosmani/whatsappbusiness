"""FastAPI app factory.

Public endpoints live under /api/v1 (engineering invariant). /healthz is
infra-only and stays unversioned.
"""

import sentry_sdk
from fastapi import APIRouter, FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.aisensy import models as aisensy_models  # noqa: F401
from app.aisensy.router import router as aisensy_router
from app.archive.router import router as archive_router
from app.digilocker.router import router as digilocker_router
from app.verification.router import router as verification_router
from app.webhooks.router import router as webhooks_router
from core.config import get_settings
from core.logging import configure_logging, correlation_id_var, new_correlation_id


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Assign every request a correlation id (or adopt the caller's)."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        cid = request.headers.get("x-request-id") or new_correlation_id()
        token = correlation_id_var.set(cid)
        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(token)
        response.headers["x-request-id"] = cid
        return response


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()

    if settings.sentry_dsn:
        sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment)

    app = FastAPI(title="WhatsApp Support Hub", version="0.1.0")
    app.add_middleware(CorrelationIdMiddleware)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # Provider callbacks live at the root (infra-facing, unversioned).
    app.include_router(webhooks_router)
    app.include_router(aisensy_router)
    app.include_router(digilocker_router)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(archive_router)
    api_v1.include_router(verification_router)
    # Phase 3+: calling router mounts here.
    app.include_router(api_v1)

    return app


app = create_app()
