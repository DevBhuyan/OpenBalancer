from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from openbalancer.providers import PROVIDER_REGISTRY
from pydantic import create_model, AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
QUICKSTART_DIR = BASE_DIR / "quickstart_curls_and_api_keys"


def _read_text(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    value = path.read_text(encoding="utf-8").strip()
    return value or None


def _extract_bearer_key(path: Path, prefix: str) -> Optional[str]:
    text = _read_text(path)
    if not text:
        return None
    match = re.search(rf"({re.escape(prefix)}[A-Za-z0-9_\-]+)", text)
    return match.group(1) if match else None


def _extract_google_key(path: Path) -> Optional[str]:
    text = _read_text(path)
    if not text:
        return None
    match = re.search(r"X-goog-api-key:\s*([A-Za-z0-9_\-]+)", text)
    return match.group(1) if match else None


def _provider_fields():
    fields = {}
    for item in PROVIDER_REGISTRY.all():
        for field in item.credential_fields:
            fields[field] = (Optional[str], Field(default=None, repr=False))
        fields[item.default_model_setting] = (str, item.default_model)
        fields[item.small_model_setting] = (str, item.small_model or item.default_model)
        fields[item.large_model_setting] = (str, item.large_model or item.default_model)
        if item.cost_rank_setting:
            fields[item.cost_rank_setting] = (int, item.cost_rank)
    return fields


def _provider_order():
    order = ["openrouter", "groq", "huggingface", "cerebras", "gemini"]
    return order + [item.name for item in PROVIDER_REGISTRY.all() if item.name not in order]


ProviderSettings = create_model("ProviderSettings", __base__=BaseSettings, **_provider_fields())


class Settings(ProviderSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "OpenBalancer"
    request_timeout_seconds: float = 60.0
    provider_order: list[str] = Field(default_factory=_provider_order)

    openrouter_http_referer: str = "http://localhost:8000"
    openrouter_app_title: str = "OpenBalancer"
    openrouter_artificial_max_concurrent: int = 5
    openrouter_artificial_rpm: int = 0
    router_max_wait_seconds: float = 30.0
    router_retry_sleep_seconds: float = 0.15
    provider_cooldown_seconds: float = 2.0
    provider_unavailable_cooldown_seconds: float = 5.0

    # API Key Authentication Settings
    require_api_key: bool = True
    openbalancer_api_key: Optional[str] = Field(default=None, repr=False)
    jwt_secret: Optional[SecretStr] = Field(
        default=None, min_length=32, validation_alias="OPENBALANCER_JWT_SECRET"
    )
    credential_key: Optional[SecretStr] = Field(
        default=None, validation_alias="OPENBALANCER_CREDENTIAL_KEY"
    )
    cors_origins: list[str] = Field(default_factory=list)

    @field_validator("cors_origins")
    @classmethod
    def explicit_origins(cls, origins: list[str]) -> list[str]:
        if "*" in origins or "null" in origins:
            raise ValueError("CORS_ORIGINS requires explicit trusted origins")
        return origins

    auth_db_path: str = Field(
        default="sqlite:///./.data/openbalancer.db",
        validation_alias=AliasChoices("DATABASE_URL", "AUTH_DB_PATH", "auth_db_path"),
    )
    auth_cache_ttl_seconds: int = Field(300, ge=0)
    auth_cache_max_size: int = Field(10000, ge=0)
    auth_negative_cache_ttl_seconds: int = Field(10, ge=0)
    auth_negative_cache_max_size: int = Field(1000, ge=0)
    db_write_flush_interval_seconds: float = Field(30, gt=0)
    db_write_batch_size: int = Field(500, ge=1, le=1000)
    db_write_buffer_capacity: int = Field(10000, ge=1)

    @field_validator("auth_db_path")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        return value

    @classmethod
    def with_quickstart_defaults(cls) -> "Settings":
        settings = cls()
        settings.groq_api_key = settings.groq_api_key or _read_text(QUICKSTART_DIR / "groq_api_key")
        settings.openrouter_api_key = settings.openrouter_api_key or _read_text(QUICKSTART_DIR / "openrouter_api_key")
        settings.cerebras_api_key = settings.cerebras_api_key or _extract_bearer_key(
            QUICKSTART_DIR / "cerebras_quickstart_curl", "csk-"
        )
        settings.gemini_api_key = settings.gemini_api_key or os.getenv("GOOGLE_API_KEY") or _extract_google_key(
            QUICKSTART_DIR / "gemini_quickstart_curl"
        )
        settings.hf_api_key = settings.hf_api_key or os.getenv("HF_TOKEN") or _read_text(QUICKSTART_DIR / "hf_api_key")
        for item in PROVIDER_REGISTRY.all():
            if not item.quickstart_file or getattr(settings, item.api_key_setting):
                continue
            text = _read_text(QUICKSTART_DIR / item.quickstart_file)
            if not text:
                continue
            if item.key_pattern:
                match = re.search(item.key_pattern, text)
                if not match:
                    continue
                text_key = match.group(1)
            else:
                text_key = text
            setattr(settings, item.api_key_setting, text_key)
            if item.account_id_setting and not getattr(settings, item.account_id_setting):
                account = re.search(r"/accounts/([a-fA-F0-9]{32})/", text)
                if account:
                    setattr(settings, item.account_id_setting, account.group(1))
        return settings


@lru_cache
def get_settings() -> Settings:
    return Settings.with_quickstart_defaults()
