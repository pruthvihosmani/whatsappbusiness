"""Application settings loaded from environment / .env (pydantic-settings).

.env is development-only. Production injects secrets at runtime via the
deploy platform or a secret manager — never baked into images.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Meta / WhatsApp Cloud API
    meta_app_secret: str = ""
    meta_access_token: str = ""
    meta_phone_number_id: str = ""
    meta_waba_id: str = ""
    webhook_verify_token: str = ""
    graph_api_version: str = "v25.0"
    graph_api_base_url: str = "https://graph.facebook.com"
    bot_autoreply_enabled: bool = False

    # AiSensy Project API / Project Webhook
    aisensy_webhook_secret: str = ""
    aisensy_project_id: str = ""
    aisensy_project_api_password: str = ""
    aisensy_api_base_url: str = "https://apis.aisensy.com/project-apis/v1"

    # DigiLocker Requester OAuth 2.0 / OpenID Connect
    digilocker_client_id: str = ""
    digilocker_client_secret: str = ""
    digilocker_redirect_uri: str = ""
    digilocker_authorize_url: str = ""
    digilocker_token_url: str = ""
    digilocker_userinfo_url: str = ""
    digilocker_scope: str = "openid profile"

    # Email ownership verification
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_starttls: bool = True
    verification_email_otp_pepper: str = ""

    # Internal university/operator status boundary
    verification_admin_token: str = ""

    # Read-only verification status lookup (MyApplications UAT)
    verification_lookup_url: str = "https://mobileapi.myapplications.io/api/verification/lookup"
    verification_lookup_api_key: str = ""
    verification_lookup_request_origin: str = ""
    verification_lookup_timeout_seconds: float = 10.0

    # Datastore
    database_url: str = "postgresql+psycopg://whatsapp:whatsapp@localhost:5432/whatsapp_hub"

    # LLM / embeddings
    openai_api_key: str = ""

    # Observability
    sentry_dsn: str = ""
    environment: str = "development"

    # Media storage (LocalStorage root; S3-compatible backend is a later swap)
    media_dir: str = "./media"

    # Retention (compliance-sensitive; see ADR-001)
    retention_days: int = 365
    recording_retention_days: int = 90


@lru_cache
def get_settings() -> Settings:
    return Settings()
