"""API tests using FastAPI's TestClient and a fake LLM (no keys, no network)."""

import pytest
from fastapi.testclient import TestClient

from backbone import main
from backbone.llm.base import LLMClient

BODY = {"messages": [{"role": "user", "content": "hi"}]}


class FakeLLM(LLMClient):
    async def generate(self, messages):
        return "hello from fake"

    def stream(self, messages):
        async def _gen():
            yield "hel"
            yield "lo"

        return _gen()


class EmptyStreamLLM(LLMClient):
    async def generate(self, messages):
        return "unused"

    def stream(self, messages):
        async def _gen():
            if False:
                yield ""

        return _gen()


@pytest.fixture
def client():
    main.app.dependency_overrides[main.get_llm] = lambda: FakeLLM()
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_chat_returns_assistant_message(client):
    response = client.post("/v1/chat", json=BODY)
    assert response.status_code == 200
    assert response.json() == {
        "message": {"role": "assistant", "content": "hello from fake"}
    }


def test_chat_rejects_invalid_role(client):
    response = client.post(
        "/v1/chat", json={"messages": [{"role": "tool", "content": "hi"}]}
    )
    assert response.status_code == 422


def test_chat_rejects_missing_messages(client):
    response = client.post("/v1/chat", json={})
    assert response.status_code == 422


def test_stream_returns_sse_tokens_and_done(client):
    response = client.post("/v1/chat/stream", json=BODY)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"token": "hel"' in response.text
    assert '"token": "lo"' in response.text
    assert "data: [DONE]" in response.text


def test_stream_still_sends_done_with_no_tokens():
    main.app.dependency_overrides[main.get_llm] = lambda: EmptyStreamLLM()
    try:
        with TestClient(main.app) as test_client:
            response = test_client.post("/v1/chat/stream", json=BODY)
            assert response.status_code == 200
            assert "data: [DONE]" in response.text
    finally:
        main.app.dependency_overrides.clear()


def test_get_llm_is_cached(monkeypatch):
    calls = []

    def fake_build_llm():
        calls.append(1)
        return FakeLLM()

    monkeypatch.setattr(main, "build_llm", fake_build_llm)
    main.get_llm.cache_clear()

    first = main.get_llm()
    second = main.get_llm()

    assert first is second
    assert len(calls) == 1

    main.get_llm.cache_clear()
