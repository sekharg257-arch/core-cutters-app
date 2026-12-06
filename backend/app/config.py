"""Application configuration for CORE CUTTERS."""

from functools import lru_cache
import os
from pathlib import Path
import re
import secrets
from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def is_serverless_readonly() -> bool:
    """Return True on Vercel / serverless platforms or when the working directory is read-only."""
    if os.getenv("VERCEL") == "1" or os.getenv("VERCEL_ENV") is not None:
        return True
    try:
        return not os.access(Path.cwd(), os.W_OK)
    except OSError:
        return True


def normalize_database_url(database_url: str | None) -> str:
    """Normalize empty, serverless SQLite, and legacy postgres:// URLs cleanly."""
    url = (database_url or "").strip()
    if not url or url == "sqlite:///./core_cutters.db":
        return "sqlite:////tmp/core_cutters.db" if is_serverless_readonly() else "sqlite:///./core_cutters.db"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "CORE CUTTERS Monitoring API"
    environment: str = Field(
        default="development",
        validation_alias=AliasChoices("environment", "ENV", "ENVIRONMENT"),
    )
    database_url: str | None = None

    # Optional Supabase integration (leave unset for local SQLite or standalone Postgres)
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    supabase_jwks_url: str | None = None

    # Security keys: generated dynamically if omitted in development.
    jwt_secret_key: str = Field(
        default="",
        validation_alias=AliasChoices("jwt_secret_key", "JWT_SECRET_KEY", "JWT_SECRET"),
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    ws_ticket_ttl_seconds: int = 30
    device_api_key: str = ""
    bootstrap_admin_username: str = ""
    bootstrap_admin_password: str = ""
    admin_initial_password: str = ""

    # Comma-separated CORS origins & trusted Host headers
    cors_origins: str = Field(
        default=(
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:8000,http://127.0.0.1:8000,"
            "https://core-cutters-app.vercel.app"
        ),
        validation_alias=AliasChoices("cors_origins", "ALLOWED_ORIGINS", "allowed_origins", "CORS_ORIGINS"),
    )
    trusted_hosts: str = Field(
        default="localhost,127.0.0.1,testserver,.vercel.app,.onrender.com",
        validation_alias=AliasChoices("trusted_hosts", "TRUSTED_HOSTS"),
    )

    # Optional environment-level webhook (e.g. n8n / Slack / Discord) & alert tuning
    alert_webhook_url: str | None = None
    alert_webhook_secret: str | None = None
    alert_webhook_format: str = "json"
    alert_webhook_min_severity: str = "WARNING"
    alert_cooldown_seconds: int = 60
    alert_hysteresis_frames: int = 2
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Gmail SMTP / API OAuth2 & Google OAuth Sign-In
    gmail_sender: str = ""
    gmail_app_password: str = ""
    gmail_token_json: str = ""
    admin_alert_gmail: str = ""
    google_client_id: str = ""

    # Mine Site Coordinates for Zero-Key Surface Weather & USGS Seismic APIs (Jharia default)
    mine_latitude: float = Field(
        default=23.7957,
        validation_alias=AliasChoices("mine_latitude", "MINE_LATITUDE", "open_meteo_latitude", "OPEN_METEO_LATITUDE"),
    )
    mine_longitude: float = Field(
        default=86.4304,
        validation_alias=AliasChoices("mine_longitude", "MINE_LONGITUDE", "open_meteo_longitude", "OPEN_METEO_LONGITUDE"),
    )

    @property
    def open_meteo_latitude(self) -> float:
        return self.mine_latitude

    @property
    def open_meteo_longitude(self) -> float:
        return self.mine_longitude

    # Gemini AI Diagnostic Advisor
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    ai_diagnosis_cache_seconds: int = 30

    # Simulator disabled by default so runtime only ingests genuine ESP32/RPi5 hardware packets
    sim_enabled_on_start: bool = False
    sim_interval_seconds: float = 2.5

    @model_validator(mode="after")
    def _apply_environment_defaults(self) -> "Settings":
        if not self.bootstrap_admin_password and self.admin_initial_password:
            self.bootstrap_admin_password = self.admin_initial_password
        if self.bootstrap_admin_password and not self.bootstrap_admin_username:
            self.bootstrap_admin_username = "admin"
        return self

    def validate_runtime_configuration(self) -> None:
        if self.environment.lower() != "production":
            return
        if len(self.jwt_secret_key) < 32:
            raise RuntimeError("JWT_SECRET_KEY must contain at least 32 characters in production.")
        if len(self.device_api_key) < 32 or self.device_api_key == "core-cutters-dev-device-key":
            raise RuntimeError("Set a unique DEVICE_API_KEY of at least 32 characters in production.")
        if self.sim_enabled_on_start:
            raise RuntimeError("SIM_ENABLED_ON_START must be false in production.")
        if "*" in self.cors_origin_list():
            raise RuntimeError("ALLOWED_ORIGINS / CORS_ORIGINS cannot contain wildcard '*' in production.")
        if bool(self.bootstrap_admin_username) != bool(self.bootstrap_admin_password):
            raise RuntimeError("Set both bootstrap admin credentials or leave both empty.")
        if self.bootstrap_admin_username:
            if not re.fullmatch(r"[a-zA-Z0-9_.-]{3,64}", self.bootstrap_admin_username):
                raise RuntimeError("BOOTSTRAP_ADMIN_USERNAME must be 3-64 letters, digits, dots, dashes, or underscores.")
            if len(self.bootstrap_admin_password) < 12:
                raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters.")
            if len(self.bootstrap_admin_password.encode("utf-8")) > 72:
                raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD cannot exceed 72 UTF-8 bytes.")

    def bootstrap_admin_credentials(self) -> tuple[str, str] | None:
        if not self.bootstrap_admin_username or not self.bootstrap_admin_password:
            return None
        return self.bootstrap_admin_username, self.bootstrap_admin_password

    def resolved_jwt_secret(self) -> str:
        if self.jwt_secret_key:
            return self.jwt_secret_key
        if self.environment.lower() == "production":
            raise RuntimeError("JWT_SECRET_KEY must be configured in production.")
        return _DEV_EPHEMERAL_SECRET

    def resolved_device_key(self) -> str:
        if self.device_api_key:
            return self.device_api_key
        if self.environment.lower() == "production":
            raise RuntimeError("DEVICE_API_KEY must be configured in production.")
        return "core-cutters-dev-device-key"

    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def trusted_host_list(self) -> list[str]:
        hosts = [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]
        return hosts or ["localhost", "127.0.0.1", "testserver"]

    def resolved_database_url(self) -> str:
        return normalize_database_url(self.database_url)


_DEV_EPHEMERAL_SECRET = secrets.token_urlsafe(32)


@lru_cache
def get_settings() -> Settings:
    return Settings()
