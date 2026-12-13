"""Pydantic request/response models."""

import pytest
from pydantic import ValidationError

from backbone.core.schemas import ChatRequest, ChatResponse, Message


def test_message_accepts_valid_roles():
    for role in ("system", "user", "assistant"):
        assert Message(role=role, content="hi").role == role


def test_message_rejects_unknown_role():
    with pytest.raises(ValidationError):
        Message(role="tool", content="hi")


def test_message_rejects_robot_role():
    with pytest.raises(ValidationError):
        Message(role="robot", content="hi")


def test_message_requires_content():
    with pytest.raises(ValidationError):
        Message(role="user")


def test_chat_request_accepts_message_list():
    req = ChatRequest(messages=[{"role": "user", "content": "Hi"}])
    assert len(req.messages) == 1
    assert req.messages[0].content == "Hi"


def test_chat_request_rejects_missing_messages():
    with pytest.raises(ValidationError):
        ChatRequest()


def test_chat_request_rejects_non_object_messages():
    with pytest.raises(ValidationError):
        ChatRequest(messages=["hello"])


def test_chat_response_serializes():
    response = ChatResponse(message=Message(role="assistant", content="hello"))
    assert response.model_dump() == {
        "message": {"role": "assistant", "content": "hello"}
    }
