"""The provider interface every LLM client implements.

Beginner: an Abstract Base Class (ABC) is a contract. It says "any LLM client must provide these methods". 
The rest of the app talks only to this interface, so swapping Gemini for Groq is a config change, not a code change.
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from backbone.core.schemas import Message


class LLMClient(ABC):
    """Every provider (hosted, local, fake) implements this interface."""

    @abstractmethod
    async def generate(self, messages: list[Message]) -> str:
        """Return the full reply text."""

    @abstractmethod
    def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        """Yield the reply in small pieces as they arrive."""
