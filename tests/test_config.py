"""Settings and the LLM_* flags.

Tests pass `_env_file=None` so they never read the maintainer's real `.env`.
"""

from types import SimpleNamespace

import pytest

from backbone import config
from backbone.config import Settings

SETTINGS_ENV = [
    "LLM_PROVIDER",
    "LLM_MODEL",
    "LLM_FALLBACKS",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENCODE_API_KEY",
    "NVIDIA_API_KEY",
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
]


@pytest.fixture
def clean_env(monkeypatch):
    """Remove LLM_* variables so defaults are deterministic."""
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)
    yield monkeypatch


def test_defaults(clean_env):
    settings = Settings(_env_file=None)

    assert settings.llm_provider == "gemini"
    assert settings.llm_model is None
    # Ollama must never be a default fallback.
    assert settings.llm_fallbacks == "groq,openrouter"
    assert "ollama" not in settings.llm_fallbacks


def test_environment_overrides_defaults(clean_env):
    clean_env.setenv("LLM_PROVIDER", "groq")
    clean_env.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    clean_env.setenv("LLM_FALLBACKS", "gemini,openrouter")
    clean_env.setenv("GROQ_API_KEY", "test-key")

    settings = Settings(_env_file=None)

    assert settings.llm_provider == "groq"
    assert settings.llm_model == "openai/gpt-oss-120b"
    assert settings.llm_fallbacks == "gemini,openrouter"
    assert settings.groq_api_key == "test-key"


def test_environment_wins_over_env_file(clean_env, tmp_path):
    env_file = tmp_path / "test.env"
    env_file.write_text("LLM_PROVIDER=openrouter\n")

    clean_env.delenv("LLM_PROVIDER", raising=False)
    assert Settings(_env_file=env_file).llm_provider == "openrouter"

    clean_env.setenv("LLM_PROVIDER", "groq")
    assert Settings(_env_file=env_file).llm_provider == "groq"


def test_unknown_variables_are_ignored(clean_env):
    clean_env.setenv("SOME_UNRELATED_SETTING", "whatever")
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "gemini"


def test_missing_env_file_is_allowed(clean_env, tmp_path):
    settings = Settings(_env_file=tmp_path / "does-not-exist.env")
    assert settings.llm_provider == "gemini"


def test_get_settings_is_cached_and_can_be_reset(monkeypatch):
    calls = []

    def fake_settings():
        calls.append(1)
        return SimpleNamespace(llm_provider="gemini")

    monkeypatch.setattr(config, "Settings", fake_settings)
    config.get_settings.cache_clear()
    first = config.get_settings()
    second = config.get_settings()

    assert first is second
    assert len(calls) == 1

    config.get_settings.cache_clear()
    third = config.get_settings()
    assert third is not first
    assert len(calls) == 2
    config.get_settings.cache_clear()
