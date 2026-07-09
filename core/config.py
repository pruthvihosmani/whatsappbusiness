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
    graph_api_version: str = "v23.0"
    graph_api_base_url: str = "https://graph.facebook.com"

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
