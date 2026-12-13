"""OpenAI-compatible HTTP client, tested with httpx.MockTransport (no network)."""

import asyncio
import json

import httpx
import pytest

from backbone.core.schemas import Message
from backbone.llm.openai_compat import OpenAICompatClient


def make_client(handler, **kwargs):
    transport = httpx.MockTransport(handler)
    return OpenAICompatClient(
        "https://example.test/v1",
        "test-key",
        "test-model",
        transport=transport,
        **kwargs,
    )


def collect(client):
    async def _collect():
        return "".join([token async for token in client.stream([Message(role="user", content="hi")])])

    return asyncio.run(_collect())


def test_generate_sends_expected_request_and_returns_content():
    seen = {}

    def handler(request: httpx.Request):
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    result = asyncio.run(
        make_client(handler).generate([Message(role="user", content="Hi")])
    )

    assert result == "hello"
    assert seen["method"] == "POST"
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"] == {
        "model": "test-model",
        "messages": [{"role": "user", "content": "Hi"}],
        "stream": False,
    }


def test_generate_handles_empty_choices():
    def handler(request):
        return httpx.Response(200, json={"choices": []})

    assert asyncio.run(make_client(handler).generate([])) == ""


def test_generate_handles_null_content():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": None}}]})

    assert asyncio.run(make_client(handler).generate([])) == ""


def test_generate_raises_on_http_error():
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(make_client(handler).generate([]))


def test_stream_yields_only_content_tokens():
    body = (
        'data: {"choices":[{"delta":{"content":"Hel"}}]}\n'
        "\n"
        'data: {"choices":[{"delta":{"content":"lo"}}]}\n'
        "\n"
        "data: [DONE]\n"
        "\n"
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "Hello"


def test_stream_ignores_comments_malformed_json_and_empty_deltas():
    body = (
        ": keep-alive\n"
        "\n"
        "data: not-json\n"
        "\n"
        'data: {"choices":[]}\n'
        "\n"
        'data: {"choices":[{"delta":{}}]}\n'
        "\n"
        'data: {"choices":[{"delta":{"content":"ok"}}]}\n'
        "\n"
        "data: [DONE]\n"
    )

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "ok"


def test_stream_raises_on_http_error():
    def handler(request):
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPStatusError):
        collect(make_client(handler))


def test_stream_stops_cleanly_without_done_marker():
    body = 'data: {"choices":[{"delta":{"content":"A"}}]}\n'

    def handler(request):
        return httpx.Response(200, content=body.encode())

    assert collect(make_client(handler)) == "A"



def test_stream_sends_stream_flag():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=b"data: [DONE]\n")

    collect(make_client(handler))
    assert seen["body"]["stream"] is True
