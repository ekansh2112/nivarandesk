"""Environment-driven settings. Secrets never have hardcoded production values."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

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

    # Drafting provider chain: draft key 1 -> draft key 2 -> TriStack (last resort).
    gemini_draft_key_1: str | None = None
    gemini_draft_key_2: str | None = None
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
    def embedding_api_keys(self) -> list[str]:
        """Deduplicated ordered list of Gemini keys for embedding failover."""
        raw: list[str] = []
        if self.gemini_api_key:
            raw.append(self.gemini_api_key.strip())
        if self.gemini_api_keys:
            raw.extend(k.strip() for k in self.gemini_api_keys.split(",") if k.strip())
        if self.gemini_embedding_fallback_key:
            raw.append(self.gemini_embedding_fallback_key.strip())
        seen: set[str] = set()
        out: list[str] = []
        for key in raw:
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out

    @property
    def has_llm(self) -> bool:
        return bool(
            self.gemini_draft_key_1
            or self.gemini_draft_key_2
            or self.tristack_api_key
            or self.gemini_api_key
        )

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
