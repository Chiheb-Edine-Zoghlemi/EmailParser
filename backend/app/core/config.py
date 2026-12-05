from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "MailPilot AI"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./data/mailpilot.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # Host names the API answers to. Anything else is rejected, which blocks
    # DNS-rebinding attacks from web pages that point their domain at 127.0.0.1.
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "[::1]"]
    serve_frontend: bool = True
    # Apply database migrations on startup (creates a missing or deleted database).
    auto_migrate: bool = True
    log_level: str = "INFO"
    gmail_credentials_file: str = "credentials/credentials.json"
    gmail_token_file: str = "credentials/token.json"
    email_batch_size: int = Field(default=100, ge=1, le=500)
    ai_batch_size: int = Field(default=5, ge=1, le=100)
    enable_gmail_modifications: bool = False
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    auto_create_entities: bool = True
    auto_create_keywords: bool = True
    auto_create_document_types: bool = True
    auto_create_confidence: float = Field(default=0.9, ge=0, le=1)
    review_confidence: float = Field(default=0.65, ge=0, le=1)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
