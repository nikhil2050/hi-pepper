"""Optional Ollama client (no Ollama server required; HTTP is mocked)."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from backbone.core.schemas import Message
from backbone.llm import ollama as ollama_module
from backbone.llm.ollama import OllamaClient


@pytest.fixture(autouse=True)
def fake_settings(monkeypatch):
    # Tests never read the real .env; inject a tiny settings stand-in.
    monkeypatch.setattr(
        ollama_module,
        "get_settings",
        lambda: SimpleNamespace(
            ollama_base_url="http://ollama.test:11434",
            ollama_model="gemma3",
        ),
    )


def make_client(handler, **kwargs):
    return OllamaClient(
        "http://ollama.test:11434",
        "test-model",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def collect(client):
    async def _collect():
        return "".join([token async for token in client.stream([Message(role="user", content="hi")])])

    return asyncio.run(_collect())


def test_defaults_come_from_settings():
    client = OllamaClient()
    assert client.base_url == "http://ollama.test:11434"
    assert client.model == "gemma3"


def test_explicit_values_override_settings():
    client = OllamaClient(base_url="http://other:9999/", model="custom")
    assert client.base_url == "http://other:9999"
    assert client.model == "custom"


def test_generate_posts_to_native_chat_endpoint():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": "local hello"}})

    result = asyncio.run(
        make_client(handler).generate([Message(role="user", content="Hi")])
    )

    assert result == "local hello"
    assert seen["url"] == "http://ollama.test:11434/api/chat"
    assert seen["body"] == {
        "model": "test-model",
        "messages": [{"role": "user", "content": "Hi"}],
        "stream": False,
    }


def test_generate_handles_missing_content():
    def handler(request):
        return httpx.Response(200, json={"message": {}})

    assert asyncio.run(make_client(handler).generate([])) == ""


def test_generate_raises_on_http_error():
    def handler(request):
        return httpx.Response(500)

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(make_client(handler).generate([]))


def test_stream_reads_ndjson_until_done():
    body = (
        '{"message":{"content":"Hel"},"done":false}\n'
        '{"message":{"content":"lo"},"done":false}\n'
        '{"message":{"content":"!"},"done":true}\n'
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "Hello"


def test_stream_skips_blank_and_malformed_lines():
    body = (
        "\n"
        "not-json\n"
        '{"message":{"content":"ok"},"done":false}\n'
        '{"done":true}\n'
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "ok"


def test_stream_raises_on_http_error():
    def handler(request):
        return httpx.Response(502)

    with pytest.raises(httpx.HTTPStatusError):
        collect(make_client(handler))


def test_stream_stops_cleanly_without_done_flag():
    body = '{"message":{"content":"A"},"done":false}\n'

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "A"


def test_stream_skips_empty_content_chunks():
    body = (
        '{"message":{"content":""},"done":false}\n'
        '{"message":{"content":"ok"},"done":false}\n'
        '{"done":true}\n'
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "ok"

