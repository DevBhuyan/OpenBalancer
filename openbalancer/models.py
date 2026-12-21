from __future__ import annotations

from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, Field, model_validator


class ChatMessage(BaseModel):
    role: str
    content: Optional[Union[str, list[dict[str, Any]]]] = None
    tool_calls: Optional[list[dict[str, Any]]] = None
    tool_call_id: Optional[str] = None

    @model_validator(mode="after")
    def require_tool_call_id(self) -> ChatMessage:
        if self.role == "tool" and not (self.tool_call_id or "").strip():
            raise ValueError("tool messages require a nonblank tool_call_id")
        return self


class ChatCompletionRequest(BaseModel):
    model: str = Field(default="auto")
    messages: list[ChatMessage]
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    max_tokens: Optional[int] = None
    max_completion_tokens: Optional[int] = None
    stream: bool = False
    provider: Optional[str] = None
    routing: Literal["fallback",
                     "fastest",
                     "cheapest",
                     "stable",
                     "slow_and_stable",
                     "balanced"] = "fallback"
    model_config = {"extra": "allow"}


class ProviderResult(BaseModel):
    provider: str
    payload: dict[str, Any]
    latency_ms: float


class ProviderHealth(BaseModel):
    name: str
    available: bool
    healthy: bool
    latency_ms: Optional[float] = None
    failures: int = 0
    total_failures: int = 0
    successes: int = 0
    failure_rate: float = 0.0
    last_error: Optional[str] = None
    in_flight: int = 0
    artificial_max_concurrent: int = 0
    artificial_rpm: int = 0
    artificial_window_used: int = 0
    cooldown_remaining_seconds: float = 0.0
    cost_rank: int = 100
