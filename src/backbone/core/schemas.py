"""Normalized request/response models shared by every channel and provider.

Beginner: these are Pydantic models. At runtime they validate JSON: a wrong role
or a missing field becomes a clear 422 error instead of a crash deep in the code.
"""

from typing import Literal

from pydantic import BaseModel


class Message(BaseModel):
    """One chat message. `Literal` restricts role to exactly these three values."""

    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """Incoming request body: a list of messages in conversation order."""

    messages: list[Message]


class ChatResponse(BaseModel):
    """Outgoing reply. FastAPI serializes this back to JSON."""

    message: Message
