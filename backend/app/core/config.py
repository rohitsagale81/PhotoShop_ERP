"""Fail-fast Pydantic v2 application settings (no hardcoded secrets)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_BACKEND_DIR = Path(__file__).resolve().parents[2]


def _normalize_pem(raw: str) -> str:
    """Support multiline PEMs and single-line env values containing literal '\\n'."""
    cleaned = raw.strip()
    if "\\n" in cleaned and "\n" not in cleaned:
        cleaned = cleaned.replace("\\n", "\n")
    return cleaned


class Settings(BaseSettings):
    """Validated runtime configuration loaded from environment / backend/.env."""

    model_config = SettingsConfigDict(
        env_file=_BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # --- Application ---
    APP_NAME: str = "PhotoStudio ERP API"
    APP_ENV: Literal["development", "testing", "staging", "production"] = "development"
    APP_DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_CURRENCY: str = "INR"
    DEFAULT_COUNTRY: str = "IN"
    LOG_LEVEL: str = "INFO"

    # --- CORS & Origins ---
    FRONTEND_ORIGIN: str = "http://localhost:5173"
    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173"

    # --- MySQL 8.0+ ---
    DATABASE_URL: str
    MIGRATION_DATABASE_URL: str | None = None
    TEST_DATABASE_URL: str | None = None
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=200)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60)

    # --- Auth & Asymmetric EdDSA (Ed25519) JWT ---
    JWT_ALGORITHM: str = "EdDSA"
    JWT_KEY_ID: str = "local-ed25519-k1"
    JWT_PRIVATE_KEY_PEM: str
    JWT_PUBLIC_KEY_PEM: str
    JWT_ISSUER: str = "http://localhost:8000"
    JWT_AUDIENCE_STUDIO: str = "photostudio-studio"
    JWT_AUDIENCE_ADMIN: str = "photostudio-admin"
    ACCESS_TOKEN_TTL_MINUTES: int = Field(default=15, ge=1, le=60)
    ADMIN_ACCESS_TOKEN_TTL_MINUTES: int = Field(default=10, ge=1, le=30)

    # --- Refresh Cookie & CSRF ---
    REFRESH_TOKEN_TTL_DAYS: int = Field(default=14, ge=1, le=30)
    REFRESH_TOKEN_ABSOLUTE_MAX_DAYS: int = Field(default=30, ge=1, le=90)
    ADMIN_REFRESH_TOKEN_TTL_HOURS: int = Field(default=8, ge=1, le=24)
    REFRESH_COOKIE_NAME: str = "ps_rt"
    REFRESH_COOKIE_SECURE: bool = False
    REFRESH_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    CSRF_COOKIE_NAME: str = "ps_csrf"
    CSRF_TOKEN_HEADER_NAME: str = "X-CSRF-Token"
    CSRF_HEADER_NAME: str = "X-Requested-With"
    CSRF_HEADER_VALUE: str = "PhotoStudioERP"

    # --- Argon2id ---
    ARGON2_MEMORY_COST_KIB: int = Field(default=65536, ge=8192)
    ARGON2_TIME_COST: int = Field(default=3, ge=1, le=10)
    ARGON2_PARALLELISM: int = Field(default=1, ge=1, le=8)

    # --- Brute-Force Protection (Strict 3-strike lockout + progressive backoff) ---
    MAX_FAILED_LOGIN_ATTEMPTS: int = Field(default=3, ge=3, le=10)
    ACCOUNT_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=240)
    ACCOUNT_LOCKOUT_MAX_MINUTES: int = Field(default=1440, ge=15, le=10080)
    LOGIN_FAILURE_JITTER_MS_MIN: int = Field(default=10, ge=0, le=200)
    LOGIN_FAILURE_JITTER_MS_MAX: int = Field(default=35, ge=0, le=400)

    # --- Tiered Rate Limiting & Optional Redis ---
    REDIS_URL: str | None = None
    RATE_LIMIT_ENABLED: bool = True
    AUTH_LOGIN_RATE_LIMIT_PER_MIN: int = Field(default=12, ge=3, le=200)
    AUTH_LOGIN_ACCOUNT_RATE_LIMIT_PER_MIN: int = Field(default=8, ge=3, le=100)
    AUTH_REGISTER_RATE_LIMIT_PER_MIN: int = Field(default=5, ge=1, le=60)
    AUTH_REFRESH_RATE_LIMIT_PER_MIN: int = Field(default=30, ge=5, le=300)
    TENANT_API_RATE_LIMIT_PER_MIN: int = Field(default=240, ge=30, le=5000)
    EXPORT_PDF_RATE_LIMIT_PER_MIN: int = Field(default=20, ge=3, le=300)
    RATE_LIMIT_SPIKE_ALERT_THRESHOLD: int = Field(default=5, ge=2, le=100)

    # --- DB Connection Timeouts ---
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=60)
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=30)
    DB_READ_TIMEOUT_SECONDS: int = Field(default=15, ge=2, le=120)
    DB_WRITE_TIMEOUT_SECONDS: int = Field(default=15, ge=2, le=120)

    # --- SaaS Billing / Trial Defaults ---
    SAAS_BILLING_PROVIDER: Literal["manual", "razorpay"] = "manual"
    DEFAULT_TRIAL_PLAN_CODE: Literal["basic", "advanced", "premium"] = "basic"
    TRIAL_DAYS: int = Field(default=14, ge=1, le=90)
    GRACE_PERIOD_DAYS: int = Field(default=7, ge=0, le=30)
    READ_ONLY_EXPIRED_DAYS: int = Field(default=30, ge=0, le=180)

    # --- Razorpay (Optional in manual pilot) ---
    RAZORPAY_KEY_ID: str | None = None
    RAZORPAY_KEY_SECRET: str | None = None
    RAZORPAY_WEBHOOK_SECRET: str | None = None

    # --- Public Landing Page RAG Chatbot (Optional external LLM/embedding keys) ---
    CHATBOT_ENABLED: bool = True
    CHATBOT_LLM_PROVIDER: Literal["local_grounded", "openai_compatible", "gemini"] = (
        "local_grounded"
    )
    CHATBOT_LLM_BASE_URL: str | None = None
    CHATBOT_LLM_API_KEY: str | None = None
    CHATBOT_LLM_MODEL: str = "gpt-4o-mini"
    CHATBOT_EMBEDDING_PROVIDER: Literal["local_hash", "openai_compatible"] = "local_hash"
    CHATBOT_EMBEDDING_BASE_URL: str | None = None
    CHATBOT_EMBEDDING_API_KEY: str | None = None
    CHATBOT_EMBEDDING_MODEL: str = "text-embedding-3-small"
    CHATBOT_LLM_TIMEOUT_SECONDS: float = Field(default=12.0, ge=2.0, le=60.0)
    CHATBOT_RATE_LIMIT_PER_MIN: int = Field(default=20, ge=5, le=200)
    CHATBOT_SESSION_RATE_LIMIT_PER_MIN: int = Field(default=15, ge=5, le=200)
    CHATBOT_SESSION_DAILY_CAP: int = Field(default=100, ge=10, le=1000)
    CHATBOT_MIN_CONFIDENCE_FOR_AUTO_ANSWER: float = Field(default=0.22, ge=0.0, le=1.0)

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated exact CORS origins allowlist."""
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_mysql_url(cls, value: str) -> str:
        parsed = make_url(value.strip())
        if not parsed.drivername.startswith("mysql"):
            raise ValueError(f"DATABASE_URL must be a MySQL URL (got '{parsed.drivername}').")
        if not parsed.database:
            raise ValueError("DATABASE_URL must specify a database name.")
        return value.strip()

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def _validate_jwt_algorithm(cls, value: str) -> str:
        if value != "EdDSA":
            raise ValueError("JWT_ALGORITHM is locked to 'EdDSA' (Ed25519).")
        return value

    @field_validator("JWT_PRIVATE_KEY_PEM")
    @classmethod
    def _validate_private_key(cls, value: str) -> str:
        pem = _normalize_pem(value)
        if not pem or "CHANGE_ME" in pem:
            raise ValueError("JWT_PRIVATE_KEY_PEM must be a valid Ed25519 PEM private key.")
        key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("JWT_PRIVATE_KEY_PEM must be an Ed25519 private key.")
        return pem

    @field_validator("JWT_PUBLIC_KEY_PEM")
    @classmethod
    def _validate_public_key(cls, value: str) -> str:
        pem = _normalize_pem(value)
        if not pem or "CHANGE_ME" in pem:
            raise ValueError("JWT_PUBLIC_KEY_PEM must be a valid Ed25519 PEM public key.")
        key = serialization.load_pem_public_key(pem.encode("utf-8"))
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("JWT_PUBLIC_KEY_PEM must be an Ed25519 public key.")
        return pem

    @model_validator(mode="after")
    def _validate_cross_field_security(self) -> Settings:
        if self.JWT_AUDIENCE_STUDIO == self.JWT_AUDIENCE_ADMIN:
            raise ValueError("JWT_AUDIENCE_STUDIO and JWT_AUDIENCE_ADMIN must be distinct.")

        # Verify public key actually matches the configured private key.
        priv = serialization.load_pem_private_key(
            self.JWT_PRIVATE_KEY_PEM.encode("utf-8"), password=None
        )
        derived_pub = priv.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        configured_pub = (
            serialization.load_pem_public_key(self.JWT_PUBLIC_KEY_PEM.encode("utf-8"))
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )
        if derived_pub != configured_pub:
            raise ValueError("JWT_PUBLIC_KEY_PEM does not match JWT_PRIVATE_KEY_PEM.")

        if self.REFRESH_COOKIE_SAMESITE == "none" and not self.REFRESH_COOKIE_SECURE:
            raise ValueError("REFRESH_COOKIE_SECURE must be true when SameSite is 'none'.")

        if self.APP_ENV == "production":
            if self.APP_DEBUG:
                raise ValueError("APP_DEBUG must be false in production.")
            if not self.REFRESH_COOKIE_SECURE:
                raise ValueError("REFRESH_COOKIE_SECURE must be true in production.")
            if "*" in self.cors_origins_list:
                raise ValueError("Wildcard '*' CORS origin is forbidden in production.")
            parsed_db = make_url(self.DATABASE_URL)
            if (parsed_db.username or "").lower() == "root":
                raise ValueError("MySQL 'root' user is forbidden in production DATABASE_URL.")
            if self.SAAS_BILLING_PROVIDER == "razorpay":
                if not all(
                    [
                        self.RAZORPAY_KEY_ID,
                        self.RAZORPAY_KEY_SECRET,
                        self.RAZORPAY_WEBHOOK_SECRET,
                    ]
                ):
                    raise ValueError(
                        "Razorpay keys and webhook secret are required when provider is 'razorpay'."
                    )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance (fails fast on misconfiguration)."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached Settings (intended for automated tests)."""
    get_settings.cache_clear()
