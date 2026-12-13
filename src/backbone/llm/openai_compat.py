"""One HTTP client for every provider that speaks the OpenAI chat API.

Beginner: many providers expose the same shape:
`POST <base_url>/chat/completions` with a bearer token and a JSON body.
So we write this once and reuse it for Gemini, Groq, OpenRouter, etc.
"""

import json
from collections.abc import AsyncIterator

import httpx

from backbone.core.schemas import Message
from backbone.llm.base import LLMClient


class OpenAICompatClient(LLMClient):
    """Works with any provider that offers an OpenAI-style /chat/completions endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 120,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        # Beginner: `transport` is an injection point. Production leaves it None
        # (real network); tests pass httpx.MockTransport so no network is used.
        self.transport = transport

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _payload(self, messages: list[Message], stream: bool) -> dict:
        # Beginner: `model_dump()` turns a Pydantic model into a plain dict.
        return {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
        }

    async def generate(self, messages: list[Message]) -> str:
        # Beginner: `async with` closes the HTTP client automatically, even on error.
        async with httpx.AsyncClient(
            timeout=self.timeout, transport=self.transport
        ) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=self._payload(messages, False),
            )
            # Raise on 4xx/5xx so callers see a clear failure instead of bad JSON.
            response.raise_for_status()
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                return ""
            return choices[0].get("message", {}).get("content") or ""

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        # Beginner: "async def" + "yield" makes this an async generator. It hands
        # back one token at a time instead of building the whole reply in memory.
        async with httpx.AsyncClient(
            timeout=None, transport=self.transport
        ) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=self._payload(messages, True),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    # The OpenAI streaming format is server-sent events:
                    # blank lines separate events, and payload lines start "data:".
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        # Ignore keep-alive or malformed chunks rather than crash.
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    text = choices[0].get("delta", {}).get("content")
                    if text:
                        yield text
