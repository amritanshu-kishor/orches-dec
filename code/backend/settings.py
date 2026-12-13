"""Centralized environment-driven runtime and security settings."""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if not raw or not raw.strip():
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


class RuntimeSettings(BaseModel):
    """Typed, validated configuration replacing scattered hardcoded limits and URLs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    api_base_url: str = Field(default="https://api.openai.com/v1", min_length=8, max_length=256)
    allow_local_provider: bool = False
    provider_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)
    provider_max_retries: int = Field(default=3, ge=1, le=6)
    provider_retry_base_seconds: float = Field(default=0.25, ge=0.05, le=5.0)
    provider_max_tokens: int = Field(default=128, ge=16, le=1024)
    provider_max_response_bytes: int = Field(default=65_536, ge=1024, le=1_048_576)
    max_vision_calls_per_case: int = Field(default=3, ge=1, le=10)

    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
    max_request_body_bytes: int = Field(default=4 * 1024 * 1024, ge=4096, le=16 * 1024 * 1024)
    max_upload_bytes: int = Field(default=1024 * 1024, ge=1024, le=8 * 1024 * 1024)
    max_upload_rows: int = Field(default=500, ge=1, le=5000)
    max_upload_columns: int = Field(default=64, ge=1, le=256)
    max_question_chars: int = Field(default=8000, ge=256, le=32_000)
    max_asset_bytes: int = Field(default=64_000_000, ge=1024, le=256_000_000)

    sqlite_timeout_seconds: float = Field(default=4.0, ge=0.5, le=30.0)
    db_pool_workers: int = Field(default=5, ge=1, le=16)
    batch_workers: int = Field(default=2, ge=1, le=8)
    decision_concurrency: int = Field(default=4, ge=1, le=16)

    @classmethod
    def load(cls) -> RuntimeSettings:
        """Load runtime and security settings from environment variables."""
        return cls(
            api_base_url=os.getenv("CDA_API_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            allow_local_provider=_env_bool("CDA_ALLOW_LOCAL_PROVIDER", False),
            provider_timeout_seconds=float(os.getenv("CDA_TIMEOUT_SECONDS", "25.0")),
            provider_max_retries=int(os.getenv("CDA_MAX_RETRIES", "3")),
            provider_retry_base_seconds=float(os.getenv("CDA_RETRY_BASE_SECONDS", "0.25")),
            provider_max_tokens=int(os.getenv("CDA_MAX_TOKENS", "128")),
            provider_max_response_bytes=int(os.getenv("CDA_MAX_RESPONSE_BYTES", "65536")),
            max_vision_calls_per_case=int(os.getenv("CDA_MAX_VISION_CALLS_PER_CASE", "3")),
            cors_origins=_env_list(
                "CDA_CORS_ORIGINS",
                ("http://127.0.0.1:5173", "http://localhost:5173"),
            ),
            max_request_body_bytes=int(
                os.getenv("CDA_MAX_REQUEST_BODY_BYTES", str(4 * 1024 * 1024))
            ),
            max_upload_bytes=int(os.getenv("CDA_MAX_UPLOAD_BYTES", str(1024 * 1024))),
            max_upload_rows=int(os.getenv("CDA_MAX_UPLOAD_ROWS", "500")),
            max_upload_columns=int(os.getenv("CDA_MAX_UPLOAD_COLUMNS", "64")),
            max_question_chars=int(os.getenv("CDA_MAX_QUESTION_CHARS", "8000")),
            max_asset_bytes=int(os.getenv("CDA_MAX_ASSET_BYTES", str(64_000_000))),
            sqlite_timeout_seconds=float(os.getenv("CDA_SQLITE_TIMEOUT_SECONDS", "4.0")),
            db_pool_workers=int(os.getenv("CDA_DB_WORKERS", "5")),
            batch_workers=int(os.getenv("CDA_BATCH_WORKERS", "2")),
            decision_concurrency=int(os.getenv("CDA_DECISION_CONCURRENCY", "4")),
        )


@lru_cache(maxsize=1)
def get_settings() -> RuntimeSettings:
    """Return cached runtime settings; call get_settings.cache_clear() in tests after env edits."""
    return RuntimeSettings.load()
