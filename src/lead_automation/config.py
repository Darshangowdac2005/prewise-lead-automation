"""Environment-backed application settings."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/leads.db")
    llm_mode: str = os.getenv("LLM_MODE", "auto").strip().lower()
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY") or None
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    gemini_input_cost_per_1m_usd: float | None = float(os.getenv("GEMINI_INPUT_COST_PER_1M_USD")) if os.getenv("GEMINI_INPUT_COST_PER_1M_USD") else None
    gemini_output_cost_per_1m_usd: float | None = float(os.getenv("GEMINI_OUTPUT_COST_PER_1M_USD")) if os.getenv("GEMINI_OUTPUT_COST_PER_1M_USD") else None
    max_automated_messages: int = max(0, int(os.getenv("MAX_AUTOMATED_MESSAGES", "2")))
    max_delivery_attempts: int = max(1, min(4, int(os.getenv("MAX_DELIVERY_ATTEMPTS", "2"))))
    booking_url: str | None = os.getenv("BOOKING_URL") or None
    webhook_secret: str | None = os.getenv("WEBHOOK_SECRET") or None
    operator_secret: str | None = os.getenv("OPERATOR_SECRET") or None
    data_hash_secret: str | None = os.getenv("DATA_HASH_SECRET") or None
    diagnostics_rate_limit: int = max(1, min(12, int(os.getenv("DIAGNOSTICS_RATE_LIMIT", "3"))))
    diagnostics_rate_window_seconds: int = max(60, int(os.getenv("DIAGNOSTICS_RATE_WINDOW_SECONDS", "300")))
    diagnostics_live_provider_test_enabled: bool = os.getenv("DIAGNOSTICS_LIVE_PROVIDER_TEST_ENABLED", "false").strip().lower() == "true"
    owner_name: str = os.getenv("OWNER_NAME", "Prewise Sales Team")
    app_env: str = os.getenv("APP_ENV", "development")

    @property
    def llm_enabled(self) -> bool:
        return self.llm_mode != "offline" and bool(self.gemini_api_key)


settings = Settings()
