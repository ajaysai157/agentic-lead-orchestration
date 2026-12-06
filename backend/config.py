"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings with safe local development defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Prewise Agentic Lead Automation"
    app_env: str = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: str = (
        "http://localhost:5173,"
        "http://127.0.0.1:5173,"
        "http://localhost:3000,"
        "https://agentic-lead-orchestration.vercel.app"
    )
    cors_origin_regex: str = r"^https://agentic-lead-orchestration(-[a-z0-9-]+)?\.vercel\.app$"

    database_url: str = "sqlite:///./data/prewise.db"

    # Security
    admin_api_key: str = "dev-admin-key-change-me"
    instagram_webhook_secret: str = "dev-instagram-secret-change-me"
    require_webhook_signature: bool = False
    rate_limit_requests_per_minute: int = 120

    # LLM Provider
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    llm_timeout_seconds: float = 25.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.1
    allow_fallback_provider: bool = True
    fallback_provider: str = "deterministic"

    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    openai_compat_model: str = ""

    # Prompt & Scoring
    active_prompt_version: str = "v2"
    hot_threshold: int = Field(default=70, ge=1, le=100)
    warm_threshold: int = Field(default=40, ge=0, le=99)
    min_confidence_threshold: float = Field(default=0.60, ge=0.0, le=1.0)
    max_clarification_rounds: int = Field(default=2, ge=0, le=5)
    clarification_timeout_hours: int = Field(default=24, ge=1, le=168)
    max_follow_ups: int = Field(default=3, ge=0, le=10)
    follow_up_cooldown_minutes: int = Field(default=60, ge=0, le=10080)

    # Communication
    communication_adapter: str = "simulated"
    outbound_webhook_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""

    # Calendar
    calendar_provider: str = "none"
    calendar_booking_link: str = ""

    @field_validator("warm_threshold")
    @classmethod
    def validate_thresholds(cls, v: int, info) -> int:
        hot = info.data.get("hot_threshold", 70)
        if v >= hot:
            raise ValueError("warm_threshold must be strictly less than hot_threshold")
        return v

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (useful in tests or runtime config updates)."""
    get_settings.cache_clear()
