"""Environment-driven settings. Secrets never have hardcoded production values."""

from __future__ import annotations

import os
import re
from functools import lru_cache

from pydantic import Field, PrivateAttr, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from backend.keypool import CooldownPool

_NUMBERED_DRAFT_KEY = re.compile(r"GEMINI_DRAFT_KEY_(\d+)", re.I)


def _unique_keys(*values: str | None) -> list[str]:
    """Strip, drop blanks and deduplicate, keeping first-seen order."""
    return list(dict.fromkeys(k.strip() for k in values if k and k.strip()))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ):
        def numbered_keys_from_env_file() -> dict[str, object]:
            # Numbered keys have no declared field, so collect them from the env file here.
            found = {
                name: value
                for name, value in getattr(dotenv_settings, "env_vars", {}).items()
                if value and _NUMBERED_DRAFT_KEY.fullmatch(name)
            }
            return {"env_file_draft_keys": found}

        return (
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
            numbered_keys_from_env_file,
        )

    # Embedding/rerank key rotation and cooldowns live as long as these settings do.
    _retrieval_pool: CooldownPool = PrivateAttr(default_factory=CooldownPool)

    @property
    def retrieval_pool(self) -> CooldownPool:
        return self._retrieval_pool

    app_name: str = "NivaranDesk"
    app_version: str = "0.2.0"
    contact_email: str = "ekanshgupta2112@gmail.com"

    database_url: str | None = None
    credit_salt: str = "dev-only-change-me"
    admin_token: str | None = None
    allowed_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,https://nivarandesk.pages.dev"
    )

    monthly_budget_inr: float = Field(default=750.0, alias="MONTHLY_BUDGET_INR")
    monthly_llm_budget_inr: float | None = Field(default=None, alias="MONTHLY_LLM_BUDGET_INR")

    gemini_api_key: str | None = None
    gemini_api_keys: str | None = None
    gemini_embedding_fallback_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = 768

    # Drafting provider chain: pooled Gemini keys (round-robin) -> TriStack (last resort).
    # GEMINI_DRAFT_KEY_3 and higher come from the process environment or .env (environment wins).
    gemini_draft_key_1: str | None = None
    gemini_draft_key_2: str | None = None
    env_file_draft_keys: dict[str, str] = Field(default_factory=dict, repr=False)
    tristack_api_key: str | None = None
    tristack_model: str = "nova-lite"
    provider_cooldown_seconds: int = 60

    # Per-visitor (IP) daily caps, on top of the existing hourly draft limit.
    draft_ip_daily: int = 3
    followup_ip_daily: int = 3

    device_pack_limit: int = 3
    ip_pack_limit: int = 9
    followups_per_pack: int = 1

    gate_ip_hourly: int = 5
    gate_ip_daily: int = 15
    draft_ip_hourly: int = 6  # burst guard; daily caps below bind at 3 drafts + 3 follow-ups
    input_char_cap: int = 2000
    trusted_proxy_hops: int = Field(default=1, ge=1)  # X-Forwarded-For hops from the right

    log_level: str = "INFO"
    debug_rss: bool = True

    usd_inr: float = 92.89
    flash_lite_input_usd_per_m: float = 0.30
    flash_lite_output_usd_per_m: float = 2.50
    embed_usd_per_m: float = 0.15

    @field_validator(
        "gemini_api_key",
        "gemini_api_keys",
        "gemini_embedding_fallback_key",
        "gemini_draft_key_1",
        "gemini_draft_key_2",
        "tristack_api_key",
        mode="before",
    )
    @classmethod
    def empty_key_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def budget_inr(self) -> float:
        if self.monthly_llm_budget_inr is not None:
            return float(self.monthly_llm_budget_inr)
        return float(self.monthly_budget_inr)

    @property
    def _draft_keys(self) -> list[str | None]:
        numbered = {
            int(m.group(1)): value
            for source in (self.env_file_draft_keys, os.environ)
            for name, value in source.items()
            if (m := _NUMBERED_DRAFT_KEY.fullmatch(name)) and int(m.group(1)) >= 3
        }
        return [
            self.gemini_draft_key_1,
            self.gemini_draft_key_2,
            *(numbered[n] for n in sorted(numbered)),
        ]

    @property
    def _general_keys(self) -> list[str | None]:
        return [
            self.gemini_api_key,
            *(self.gemini_api_keys or "").split(","),
            self.gemini_embedding_fallback_key,
        ]

    @property
    def gemini_key_pool(self) -> list[str]:
        """Every Gemini key once, draft keys first (drafting order)."""
        return _unique_keys(*self._draft_keys, *self._general_keys)

    @property
    def embedding_api_keys(self) -> list[str]:
        """The same pool, general keys first (embedding and rerank order)."""
        return _unique_keys(*self._general_keys, *self._draft_keys)

    @property
    def has_llm(self) -> bool:
        return bool(self.gemini_key_pool or self.tristack_api_key)

    @property
    def has_embeddings(self) -> bool:
        return bool(self.embedding_api_keys)

    def token_cost_inr(self, input_tokens: int, output_tokens: int) -> float:
        inr = (
            (input_tokens / 1_000_000) * self.flash_lite_input_usd_per_m
            + (output_tokens / 1_000_000) * self.flash_lite_output_usd_per_m
        ) * self.usd_inr
        return round(inr, 6)

    def embed_cost_inr(self, tokens: int) -> float:
        return round((tokens / 1_000_000) * self.embed_usd_per_m * self.usd_inr, 6)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
