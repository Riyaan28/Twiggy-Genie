"""Application configuration driven by environment variables (SRS Chapter 42.4)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Single source of truth for all runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=(Path(__file__).resolve().parents[3] / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- Core ----
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy"
    token_pepper: str = Field(
        default="",
        description="32+ random bytes (base64/urlsafe) used as HMAC key for token hashes.",
    )
    allowed_origins: str = "http://localhost:5173"
    public_base_url: str = "http://localhost:8000"
    render_external_hostname: str = ""
    enable_docs: bool | None = None

    # ---- LLM providers ----
    llm_provider_order: str = "gemini,groq,openrouter"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    ollama_base_url: str = ""
    llm_model_gemini: str = ""
    llm_model_groq: str = ""
    llm_model_openrouter: str = ""
    llm_timeout: int = Field(default=20, ge=1, le=120)
    llm_max_turn_seconds: int = Field(default=40, ge=5, le=180)

    # ---- Ordering rules ----
    confirmation_ttl_seconds: int = Field(default=600, ge=30, le=3600)
    high_value_threshold: int = Field(default=2000, ge=1)
    max_qty_per_line: int = Field(default=20, ge=1, le=100)
    strict_open_hours: bool = True

    # ---- Simulator ----
    sim_time_scale: int = Field(default=1, ge=1, le=1000)
    cancel_window_seconds: int = Field(default=30, ge=0, le=3600)

    # ---- Data ----
    seed_on_start: bool | Literal["checksum"] = True
    dataset_dir: str = "data/twiggy_genie_v1"  # DEV-02: original repo location

    # ---- Evaluation and test hooks (hooks must stay false in production) ----
    eval_token_enabled: bool = True
    eval_user_cap: int = Field(default=2000, ge=1)
    enable_test_hooks: bool = False
    test_hook_key: str = ""

    # ---- Bonus features ----
    voice_server_stt: bool = False
    weather_enabled: bool = True
    weather_cache_minutes: int = Field(default=30, ge=1, le=1440)

    # ---- Logging ----
    log_level: str = "INFO"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def llm_provider_list(self) -> list[str]:
        return [p.strip() for p in self.llm_provider_order.split(",") if p.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def enforce_open_hours(self) -> bool:
        return self.app_env != "test" or self.strict_open_hours

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return not self.is_production

    def validate_runtime(self) -> None:
        """Fail fast on insecure or missing production configuration."""
        if self.is_production:
            if len(self.token_pepper) < 32 or self.token_pepper.lower().startswith(
                ("change-me", "dev-only")
            ):
                raise ValueError(
                    "TOKEN_PEPPER must be at least 32 characters "
                    "and not a placeholder in production."
                )
            if self.enable_test_hooks:
                raise ValueError("ENABLE_TEST_HOOKS must be false in production.")

    def validate_auth_startup(self) -> None:
        """Require a configured pepper before serving authenticated requests."""
        if len(self.token_pepper.encode()) < 32 or self.token_pepper.lower().startswith(
            ("change-me", "dev-only")
        ):
            raise ValueError("Set TOKEN_PEPPER to at least 32 random bytes before startup.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
