"""Application settings.

Beginner: `pydantic-settings` reads environment variables into a typed object.
Field names map to env vars case-insensitively: `llm_provider` reads `LLM_PROVIDER`.
`env_file=".env"` means the app also reads a local `.env` at runtime; tests pass
`Settings(_env_file=None)` so they never touch the maintainer's real secrets.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Reads values from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Which LLM to use: change these flags, not the code ---
    # Beginner: this string is the "provider gate". Modules never hard-code a
    # provider; the factory reads this one value and builds the right client.
    llm_provider: str = "gemini"
    llm_model: str | None = None  # None = the provider's default model
    # Hosted free-tier providers only. Ollama is intentionally not a default.
    llm_fallbacks: str = "groq,openrouter"

    # --- API keys (only the ones you use) ---
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    opencode_api_key: str | None = None
    nvidia_api_key: str | None = None

    # --- "custom" provider: any OpenAI-compatible endpoint ---
    llm_base_url: str | None = None
    llm_api_key: str | None = None

    # --- Ollama (optional fallback; never installed by default) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3"  # VERIFY: only used if Ollama is run manually


# Beginner: `lru_cache` stores the result of the first call and returns the same
# Settings object afterwards. Tests call `get_settings.cache_clear()` to reset it.
# We do NOT create settings at import time, so importing this module never reads
# the maintainer's `.env`.
@lru_cache
def get_settings() -> Settings:
    """Build the settings object once, on first use."""
    return Settings()
