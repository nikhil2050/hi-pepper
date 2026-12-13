"""Provider presets and the LLM_PROVIDER flag.

Beginner: a factory is a function that builds the right object for you. 
    This is the ONLY module allowed to know provider names and default model IDs, 
    so switching providers is a config change rather than an edit across the codebase.
"""

import logging

from backbone.config import get_settings
from backbone.llm.base import LLMClient
from backbone.llm.fallback import FallbackClient
from backbone.llm.openai_compat import OpenAICompatClient

log = logging.getLogger(__name__)

# name -> (base URL, settings field holding the API key, default model)
# VERIFY: free model names and endpoints change often; check each provider console.
PRESETS: dict[str, tuple[str, str, str]] = {
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini_api_key",
        "gemini-3.5-flash-lite",
    ),
    "groq": ("https://api.groq.com/openai/v1", "groq_api_key", "openai/gpt-oss-120b"),
    "openrouter": (
        "https://openrouter.ai/api/v1",
        "openrouter_api_key",
        "google/gemma-4-31b-it:free",
    ),
    "opencode_zen": (
        "https://opencode.ai/zen/v1",
        "opencode_api_key",
        "deepseek-v4-flash-free",
    ),
    "nvidia_nim": (
        "https://integrate.api.nvidia.com/v1",
        "nvidia_api_key",
        "nvidia/nemotron-3-ultra-550b-a55b",
    ),
}
PROVIDER_NAMES = sorted([*PRESETS, "ollama", "custom"])


def build_client(name: str, model: str | None = None) -> LLMClient:
    """Build one client from a provider name, or raise ValueError if unusable."""
    name = name.strip().lower()
    settings = get_settings()

    if name == "ollama":
        # Beginner: import inside the branch = lazy import. If the optional file
        # or local server is absent, nothing else in the project breaks.
        from backbone.llm.ollama import OllamaClient

        return OllamaClient(model=model)

    if name == "custom":
        if not (settings.llm_base_url and settings.llm_api_key and model):
            raise ValueError("custom needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
        return OpenAICompatClient(
            settings.llm_base_url, settings.llm_api_key, model
        )

    if name not in PRESETS:
        raise ValueError(
            f"Unknown provider '{name}'. Choose one of: {', '.join(PROVIDER_NAMES)}"
        )

    base_url, key_field, default_model = PRESETS[name]
    api_key = getattr(settings, key_field)
    if not api_key:
        raise ValueError(f"Set {key_field.upper()} to use provider '{name}'")
    return OpenAICompatClient(base_url, api_key, model or default_model)


def build_llm() -> LLMClient:
    """Main provider from LLM_PROVIDER, then the LLM_FALLBACKS list in order."""
    settings = get_settings()
    clients = [build_client(settings.llm_provider, settings.llm_model)]

    # Beginner: split the comma list and skip blanks, so "groq,,openrouter" is fine.
    for name in (n.strip() for n in settings.llm_fallbacks.split(",")):
        if not name:
            continue
        try:
            clients.append(build_client(name))
        except ValueError as e:
            # A missing key should not stop the app; just skip that fallback.
            log.warning("Skipping fallback '%s': %s", name, e)

    return clients[0] if len(clients) == 1 else FallbackClient(clients)
