from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_WEAK_JWT_SECRETS = {
    "",
    "dev-insecure-secret-change-in-production-32chars",
    "replace-with-a-long-random-hex-secret-at-least-32-chars",
    "changeme",
    "secret",
    "your-secret-key",
}
_DEV_ENVIRONMENTS = {"development", "dev", "local", "test", "testing"}


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "SA-ZVERSE-AI Backend API"
    app_version: str = "1.0.0"
    environment: str = Field(default="development", alias="ENVIRONMENT")

    # Auth mode: "legacy" (existing FastAPI JWT) | "supabase" (Supabase Auth tokens)
    auth_mode: str = Field(default="legacy", alias="AUTH_MODE")

    # Supabase
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_publishable_key: str = Field(default="", alias="SUPABASE_PUBLISHABLE_KEY")
    supabase_jwt_audience: str = Field(
        default="authenticated",
        alias="SUPABASE_JWT_AUDIENCE",
    )
    supabase_jwks_url: str = Field(default="", alias="SUPABASE_JWKS_URL")
    # Optional legacy HS256 Supabase JWT secret (distinct from FastAPI JWT_SECRET_KEY)
    supabase_jwt_secret: str = Field(default="", alias="SUPABASE_JWT_SECRET")

    # JWT Authentication (no hardcoded fallback secret; validated below)
    jwt_secret_key: str = Field(default="", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=480, alias="JWT_EXPIRE_MINUTES")

    # CORS
    frontend_origin: str = Field(default="http://localhost:5173", alias="FRONTEND_ORIGIN")
    # Email verification redirect URL (configurable per environment; never hardcoded for prod).
    frontend_auth_callback_url: str = Field(
        default="",
        alias="FRONTEND_AUTH_CALLBACK_URL",
    )

    # Evaluation stage unlock threshold (0 = require all submitted projects, min 1)
    level1_required_finalizations: int = Field(
        default=0,
        alias="LEVEL1_REQUIRED_FINALIZATIONS",
    )

    # Google Drive Service Account (optional for private Drive video streaming)
    google_service_account_json: str = Field(
        default="",
        alias="GOOGLE_SERVICE_ACCOUNT_JSON",
    )
    google_service_account_file: str = Field(
        default="",
        alias="GOOGLE_SERVICE_ACCOUNT_FILE",
    )

    # Google Drive OAuth 2.0 (free single-organizer account refresh token for files.copy)
    # Direct participant links are the default even when legacy credentials remain installed.
    drive_copy_enabled: bool = Field(default=False, alias="DRIVE_COPY_ENABLED")
    google_oauth_client_id: str = Field(
        default="",
        alias="GOOGLE_OAUTH_CLIENT_ID",
    )
    google_oauth_client_secret: str = Field(
        default="",
        alias="GOOGLE_OAUTH_CLIENT_SECRET",
    )
    google_oauth_refresh_token: str = Field(
        default="",
        alias="GOOGLE_OAUTH_REFRESH_TOKEN",
    )
    google_drive_organizer_folder_id: str = Field(
        default="",
        alias="GOOGLE_DRIVE_ORGANIZER_FOLDER_ID",
    )
    google_drive_organizer_email: str = Field(
        default="",
        alias="GOOGLE_DRIVE_ORGANIZER_EMAIL",
    )

    # Local upload directory for multipart attachments
    upload_dir: str = Field(default="./uploads", alias="UPLOAD_DIR")
    # Set to false on ephemeral hosts (e.g., Render Free) so participants are
    # guided to Google Drive links instead of losing files on restart/sleep.
    allow_local_uploads: bool = Field(default=True, alias="ALLOW_LOCAL_UPLOADS")

    # Optional Redis URL for multi-worker shared rate limiting
    redis_url: str = Field(default="", alias="REDIS_URL")
    # Comma-separated reverse-proxy IPs/CIDRs trusted to supply X-Forwarded-For.
    # Leave empty to ignore X-Forwarded-For completely (never trust arbitrary headers).
    trusted_proxy_ips: str = Field(default="", alias="TRUSTED_PROXY_IPS")
    # Explicit opt-in for single-worker staging/production ONLY when Redis is
    # intentionally omitted (default False -> fail closed in staging/production).
    allow_in_memory_rate_limit: bool = Field(
        default=False,
        alias="ALLOW_IN_MEMORY_RATE_LIMIT",
    )

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        env = self.environment.strip().lower()
        secret = self.jwt_secret_key.strip()

        if secret in _WEAK_JWT_SECRETS or len(secret) < 32:
            if env in _DEV_ENVIRONMENTS and not secret:
                # Ephemeral process-local secret for dev/test when JWT_SECRET_KEY is unset.
                self.jwt_secret_key = secrets.token_urlsafe(48)
            else:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong non-default secret "
                    "of at least 32 characters."
                )

        if self.jwt_algorithm.upper() not in {"HS256", "HS384", "HS512"}:
            raise ValueError("Unsupported JWT_ALGORITHM; use HS256, HS384, or HS512.")

        normalized_mode = self.auth_mode.strip().lower()
        if normalized_mode not in {"legacy", "supabase"}:
            raise ValueError("Unsupported AUTH_MODE; use 'legacy' or 'supabase'.")
        self.auth_mode = normalized_mode

        return self

    @property
    def supabase_issuer(self) -> str:
        base = self.supabase_url.strip().rstrip("/")
        return f"{base}/auth/v1" if base else ""

    @property
    def effective_supabase_jwks_url(self) -> str:
        explicit = self.supabase_jwks_url.strip()
        if explicit:
            return explicit
        issuer = self.supabase_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else ""

    @property
    def effective_auth_callback_url(self) -> str:
        is_dev = self.environment.strip().lower() in _DEV_ENVIRONMENTS
        explicit = self.frontend_auth_callback_url.strip()
        if explicit:
            lower = explicit.lower()
            if not is_dev and ("localhost" in lower or "127.0.0.1" in lower):
                raise ValueError(
                    "FRONTEND_AUTH_CALLBACK_URL must not point to localhost in production/staging."
                )
            return explicit
        if is_dev:
            return "http://localhost:5173/auth/callback"
        first_origin = self.frontend_origin.split(",")[0].strip().rstrip("/")
        lower_origin = first_origin.lower()
        if not first_origin or "localhost" in lower_origin or "127.0.0.1" in lower_origin:
            raise ValueError(
                "FRONTEND_AUTH_CALLBACK_URL or a non-localhost FRONTEND_ORIGIN must be set in production/staging."
            )
        return f"{first_origin}/auth/callback"

    @property
    def cors_origins(self) -> list[str]:
        origins: set[str] = set()
        if self.environment.strip().lower() in _DEV_ENVIRONMENTS:
            origins.update({"http://localhost:5173", "http://127.0.0.1:5173"})
        for item in self.frontend_origin.split(","):
            cleaned = item.strip().rstrip("/")
            if cleaned:
                origins.add(cleaned)
        return sorted(origins)

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
