"""FastAPI entry point: health, chat, and streaming chat.

Beginner: FastAPI turns type hints into validation and docs. `Depends(get_llm)`
means "call get_llm and pass the result in" — tests can swap that dependency for
a fake, so no API key or network is needed.
"""

import json
from functools import lru_cache

from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse

from backbone.core.schemas import ChatRequest, ChatResponse, Message
from backbone.llm.base import LLMClient
from backbone.llm.factory import build_llm

app = FastAPI(title="Chatbot Backbone")


@lru_cache
def get_llm() -> LLMClient:
    """Built once, on first use, from the LLM_* settings."""
    return build_llm()


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, llm: LLMClient = Depends(get_llm)):
    # Beginner: FastAPI has already parsed and validated the JSON into ChatRequest.
    text = await llm.generate(req.messages)
    return ChatResponse(message=Message(role="assistant", content=text))


@app.post("/v1/chat/stream")
async def chat_stream(req: ChatRequest, llm: LLMClient = Depends(get_llm)):
    # Beginner: an SSE (server-sent events) response is a stream of text lines.
    # Each event starts "data: " and ends with a blank line. Browsers can consume
    # it token by token, so the user sees progress before the reply is finished.
    async def event_stream():
        async for token in llm.stream(req.messages):
            yield f"data: {json.dumps({'token': token})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
