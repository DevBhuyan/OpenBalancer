from __future__ import annotations

import time
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

import httpx

from openbalancer.models import ChatCompletionRequest, ProviderResult
from openbalancer.providers.base import ProviderAdapter, ProviderError, request_body


@asynccontextmanager
async def _transport(provider: str):
    try:
        yield
    except httpx.RequestError as exc:
        raise ProviderError(provider, f"Transport error: {type(exc).__name__}") from exc


class OpenAICompatibleProvider(ProviderAdapter):
    supports_streaming = True

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str | None,
        default_model: str,
        timeout_seconds: float,
        small_model: str | None = None,
        large_model: str | None = None,
        use_max_tokens: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.use_max_tokens = use_max_tokens
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_profiles = {
            "default": default_model,
            "small": small_model or default_model,
            "large": large_model or default_model,
        }
        self.timeout_seconds = timeout_seconds
        self.extra_headers = extra_headers or {}

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        headers.update(self.extra_headers)
        return headers

    def _body(self, request: ChatCompletionRequest) -> dict:
        body = request_body(request, self.model_profiles)
        if self.use_max_tokens:
            limit = body.pop("max_completion_tokens", None)
            if limit is not None:
                body["max_tokens"] = limit
        return body

    async def chat(self, request: ChatCompletionRequest) -> ProviderResult:
        if not self.available:
            raise ProviderError(self.name, "missing API key")

        body = self._body(request)
        body["stream"] = False
        started = time.perf_counter()
        async with _transport(self.name), httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=body,
            )
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code >= 400:
            raise ProviderError(self.name, response.text, response.status_code)

        payload = response.json()
        payload.setdefault("openbalancer", {})["provider"] = self.name
        return ProviderResult(provider=self.name, payload=payload, latency_ms=latency_ms)

    async def list_models(self) -> list[str]:
        if not self.available:
            return []

        async with _transport(self.name), httpx.AsyncClient(timeout=min(self.timeout_seconds, 8.0)) as client:
            response = await client.get(
                f"{self.base_url}/models",
                headers=self._headers(),
            )
        if response.status_code >= 400:
            raise ProviderError(self.name, response.text, response.status_code)

        payload = response.json()
        models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(models, list):
            return []

        ids: list[str] = []
        for model in models:
            if isinstance(model, dict) and isinstance(model.get("id"), str):
                ids.append(model["id"])
            elif isinstance(model, str):
                ids.append(model)
        return ids

    async def stream_chat(self, request: ChatCompletionRequest) -> AsyncIterator[bytes]:
        if not self.available:
            raise ProviderError(self.name, "missing API key")

        body = self._body(request)
        body["stream"] = True
        async with _transport(self.name), httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=body,
            ) as response:
                if response.status_code >= 400:
                    text = await response.aread()
                    raise ProviderError(self.name, text.decode("utf-8", errors="replace"), response.status_code)
                async for chunk in response.aiter_bytes():
                    yield chunk
