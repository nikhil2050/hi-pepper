"""Factory: provider selection, presets, validation, and fallback assembly."""

from types import SimpleNamespace

import pytest

from backbone.llm import factory
from backbone.llm.fallback import FallbackClient
from backbone.llm.ollama import OllamaClient
from backbone.llm.openai_compat import OpenAICompatClient


def make_settings(**overrides):
    base = dict(
        llm_provider="gemini",
        llm_model=None,
        llm_fallbacks="",
        gemini_api_key="gemini-key",
        groq_api_key="groq-key",
        openrouter_api_key="openrouter-key",
        opencode_api_key="zen-key",
        nvidia_api_key="nvidia-key",
        llm_base_url=None,
        llm_api_key=None,
        ollama_base_url="http://localhost:11434",
        ollama_model="gemma3",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture
def settings(monkeypatch):
    def _set(**overrides):
        value = make_settings(**overrides)
        monkeypatch.setattr(factory, "get_settings", lambda: value)
        return value

    return _set


@pytest.fixture(autouse=True)
def patch_ollama_settings(monkeypatch):
    # OllamaClient reads settings from its own module.
    from backbone.llm import ollama as ollama_module

    monkeypatch.setattr(
        ollama_module,
        "get_settings",
        lambda: SimpleNamespace(
            ollama_base_url="http://localhost:11434",
            ollama_model="gemma3",
        ),
    )


def test_provider_names_are_sorted_and_complete():
    assert factory.PROVIDER_NAMES == sorted(factory.PROVIDER_NAMES)
    for name in ("gemini", "groq", "openrouter", "opencode_zen", "nvidia_nim"):
        assert name in factory.PROVIDER_NAMES
    assert "ollama" in factory.PROVIDER_NAMES
    assert "custom" in factory.PROVIDER_NAMES


def test_unknown_provider_raises_with_choices(settings):
    settings()
    with pytest.raises(ValueError) as exc:
        factory.build_client("bedrock")

    message = str(exc.value)
    assert "Unknown provider 'bedrock'" in message
    assert "gemini" in message


@pytest.mark.parametrize(
    "provider,key_field,url,model",
    [
        ("gemini", "gemini_api_key", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.5-flash-lite"),
        ("groq", "groq_api_key", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
        ("openrouter", "openrouter_api_key", "https://openrouter.ai/api/v1", "google/gemma-4-31b-it:free"),
        ("opencode_zen", "opencode_api_key", "https://opencode.ai/zen/v1", "deepseek-v4-flash-free"),
        ("nvidia_nim", "nvidia_api_key", "https://integrate.api.nvidia.com/v1", "nvidia/nemotron-3-ultra-550b-a55b"),
    ],
)
def test_presets_build_openai_compatible_clients(settings, provider, key_field, url, model):
    settings(**{key_field: "secret"})

    client = factory.build_client(provider)

    assert isinstance(client, OpenAICompatClient)
    assert client.base_url == url
    assert client.api_key == "secret"
    assert client.model == model


def test_missing_provider_key_raises(settings):
    settings(groq_api_key=None)
    with pytest.raises(ValueError, match="Set GROQ_API_KEY"):
        factory.build_client("groq")


def test_model_override_wins(settings):
    settings()
    client = factory.build_client("gemini", model="my-model")
    assert client.model == "my-model"


def test_provider_name_is_normalized(settings):
    settings()
    client = factory.build_client("  GROQ  ")
    assert client.base_url == "https://api.groq.com/openai/v1"


def test_custom_requires_base_url_key_and_model(settings):
    settings()
    with pytest.raises(ValueError, match="custom needs LLM_BASE_URL"):
        factory.build_client("custom", model="m")

    settings(llm_base_url="https://my.endpoint/v1", llm_api_key="k")
    client = factory.build_client("custom", model="m")
    assert isinstance(client, OpenAICompatClient)
    assert client.base_url == "https://my.endpoint/v1"
    assert client.api_key == "k"
    assert client.model == "m"


def test_ollama_is_built_lazily(settings):
    settings()
    client = factory.build_client("ollama", model="mistral")
    assert isinstance(client, OllamaClient)
    assert client.model == "mistral"


def test_build_llm_returns_single_client_without_fallbacks(settings):
    settings(llm_provider="gemini", llm_fallbacks="")
    client = factory.build_llm()
    assert isinstance(client, OpenAICompatClient)


def test_build_llm_builds_fallback_chain_in_order(settings, caplog):
    settings(llm_provider="gemini", llm_fallbacks=" groq, openrouter ")
    client = factory.build_llm()

    assert isinstance(client, FallbackClient)
    assert len(client.clients) == 3
    assert client.clients[0].base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert client.clients[1].base_url == "https://api.groq.com/openai/v1"
    assert client.clients[2].base_url == "https://openrouter.ai/api/v1"


def test_build_llm_skips_invalid_fallback_with_warning(settings, caplog):
    settings(llm_provider="gemini", llm_fallbacks="groq,nope", groq_api_key=None)
    client = factory.build_llm()

    # All fallbacks were skipped, so the main client is returned directly.
    assert isinstance(client, OpenAICompatClient)
    assert "Skipping fallback 'groq'" in caplog.text
    assert "Skipping fallback 'nope'" in caplog.text


def test_build_llm_ignores_empty_fallback_entries(settings):
    settings(llm_provider="gemini", llm_fallbacks="groq,,openrouter,")
    client = factory.build_llm()
    assert len(client.clients) == 3


def test_build_llm_raises_if_main_provider_invalid(settings):
    settings(llm_provider="gemini", gemini_api_key=None)
    with pytest.raises(ValueError, match="Set GEMINI_API_KEY"):
        factory.build_llm()
