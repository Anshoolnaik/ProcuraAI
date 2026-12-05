"""Application settings, loaded from environment variables (see .env.example)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # One .env at the repo root serves docker compose and local runs from backend/.
    # Real environment variables always take precedence over the file.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_name: str = "ProcuraAI"
    environment: str = "development"

    database_url: str = "postgresql+psycopg://procura:procura@localhost:5433/procura"

    jwt_secret: str = "dev-only-insecure-jwt-secret-change-me-0123456789"
    jwt_algorithm: str = "HS256"
    jwt_expires_minutes: int = 60 * 8

    cors_origins: list[str] = ["http://localhost:3000"]

    # AI provider: "gemini" or "mock" (mock = deterministic, no network, used by tests and keyless demos)
    llm_provider: str = "mock"
    gemini_api_key: str = ""
    llm_model: str = "gemini-3.5-flash"
    llm_fallback_model: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-2"
    embedding_dim: int = 768
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 3

    upload_dir: str = "./uploads"
    max_upload_mb: int = 10


_DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me-0123456789"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.environment != "development" and settings.jwt_secret == _DEV_JWT_SECRET:
        raise RuntimeError("JWT_SECRET must be set outside development")
    if len(settings.jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return settings
