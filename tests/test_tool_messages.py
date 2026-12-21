import pytest
from pydantic import ValidationError

from openbalancer.models import ChatCompletionRequest
from openbalancer.providers.base import request_body


@pytest.mark.parametrize("stream", [False, True])
def test_tool_history_survives_provider_serialization(stream):
    calls = [
        {"id": key, "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        for key in ("call_a", "call_b")
    ]
    messages = [
        {"role": "user", "content": "Compare both."},
        {"role": "assistant", "tool_calls": calls},
        {"role": "tool", "tool_call_id": "call_b", "content": "second"},
        {"role": "tool", "tool_call_id": "call_a", "content": "first"},
    ]
    request = ChatCompletionRequest(messages=messages, stream=stream)
    body = request_body(request, {"default": "test-model"})

    assert body["messages"] == messages
    assert body["stream"] is stream


@pytest.mark.parametrize("fields", [{}, {"tool_call_id": None}, {"tool_call_id": "  "}])
def test_tool_message_requires_a_nonblank_call_id(fields):
    with pytest.raises(ValidationError, match="tool_call_id"):
        ChatCompletionRequest(messages=[{"role": "tool", "content": "result", **fields}])
