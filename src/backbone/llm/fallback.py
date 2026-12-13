"""Try each provider in order until one works.

Beginner: this is a "chain of responsibility". 
Each client is independent; the fallback client only decides who gets the next attempt.
"""

import logging
from collections.abc import AsyncIterator

from backbone.core.schemas import Message
from backbone.llm.base import LLMClient

log = logging.getLogger(__name__)


class FallbackClient(LLMClient):
    """Tries each client in order; moves on when one fails."""

    def __init__(self, clients: list[LLMClient]):
        self.clients = clients

    async def generate(self, messages: list[Message]) -> str:
        last_error: Exception | None = None
        for client in self.clients:
            try:
                return await client.generate(messages)
            except Exception as e:  # rate limit, outage, bad key...
                log.warning("%s failed: %s", type(client).__name__, e)
                last_error = e
        raise RuntimeError("All LLM providers failed") from last_error

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        last_error: Exception | None = None
        for client in self.clients:
            started = False
            try:
                async for token in client.stream(messages):
                    started = True
                    yield token
                return
            except Exception as e:
                # Beginner: once bytes have reached the user we cannot silently
                # switch providers, because the reply would be half one model and
                # half another. Only fail over before the first token.
                if started:
                    raise
                log.warning("%s failed: %s", type(client).__name__, e)
                last_error = e
        raise RuntimeError("All LLM providers failed") from last_error
