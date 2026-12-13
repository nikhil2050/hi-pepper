"""Optional local Ollama client.

AGENTS.md: Ollama is never installed, never a dependency, and never a default.
This module is kept optional and is imported lazily by the factory, 
so deleting it does not break the rest of the project.
"""

import json
from collections.abc import AsyncIterator

import httpx

from backbone.config import get_settings
from backbone.core.schemas import Message
from backbone.llm.base import LLMClient


class OllamaClient(LLMClient):
    """Talks to a locally running Ollama server over its native HTTP API."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 120,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        # Beginner: `x or y` falls back to y when x is None or empty.
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.timeout = timeout
        self.transport = transport

    def _payload(self, messages: list[Message], stream: bool) -> dict:
        return {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
        }

    async def generate(self, messages: list[Message]) -> str:
        async with httpx.AsyncClient(
            timeout=self.timeout, transport=self.transport
        ) as client:
            response = await client.post(
                f"{self.base_url}/api/chat", json=self._payload(messages, False)
            )
            response.raise_for_status()
            return response.json().get("message", {}).get("content") or ""

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        # Beginner: Ollama streams one JSON object per line (NDJSON), not SSE.
        async with httpx.AsyncClient(
            timeout=None, transport=self.transport
        ) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=self._payload(messages, True),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("done"):
                        break
                    text = chunk.get("message", {}).get("content")
                    if text:
                        yield text
