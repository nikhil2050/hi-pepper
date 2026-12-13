"""Fallback client: try providers in order, fail over only before the first token."""

import asyncio
import logging

import pytest

from backbone.core.schemas import Message
from backbone.llm.base import LLMClient
from backbone.llm.fallback import FallbackClient

MSGS = [Message(role="user", content="hi")]


class Down(LLMClient):
    async def generate(self, messages):
        raise RuntimeError("down")

    def stream(self, messages):
        async def _gen():
            raise RuntimeError("down")
            yield ""  # pragma: no cover

        return _gen()


class FlakyStream(LLMClient):
    async def generate(self, messages):
        raise RuntimeError("down")

    def stream(self, messages):
        async def _gen():
            yield "partial"
            raise RuntimeError("mid-stream")

        return _gen()


class Up(LLMClient):
    async def generate(self, messages):
        return "ok"

    def stream(self, messages):
        async def _gen():
            yield "o"
            yield "k"

        return _gen()


def collect(client):
    async def _collect():
        return "".join([token async for token in client.stream(MSGS)])

    return asyncio.run(_collect())


def test_generate_uses_first_working_client(caplog):
    with caplog.at_level(logging.WARNING):
        result = asyncio.run(FallbackClient([Down(), Up()]).generate(MSGS))

    assert result == "ok"
    assert "Down failed: down" in caplog.text


def test_generate_raises_when_all_fail():
    with pytest.raises(RuntimeError, match="All LLM providers failed"):
        asyncio.run(FallbackClient([Down(), Down()]).generate(MSGS))


def test_stream_fails_over_before_first_token():
    assert collect(FallbackClient([Down(), Up()])) == "ok"


def test_stream_does_not_fail_over_after_first_token():
    with pytest.raises(RuntimeError, match="mid-stream"):
        collect(FallbackClient([FlakyStream(), Up()]))


def test_stream_raises_when_all_fail():
    with pytest.raises(RuntimeError, match="All LLM providers failed"):
        collect(FallbackClient([Down(), Down()]))


def test_empty_client_list_raises():
    with pytest.raises(RuntimeError, match="All LLM providers failed"):
        asyncio.run(FallbackClient([]).generate(MSGS))
