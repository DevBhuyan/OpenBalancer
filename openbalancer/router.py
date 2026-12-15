from __future__ import annotations
import asyncio
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from collections.abc import AsyncIterator
from typing import Optional
from openbalancer import telemetry
from openbalancer.models import (
    ChatCompletionRequest,
    ProviderHealth,
    ProviderResult
)
from openbalancer.providers import (
    PROVIDER_REGISTRY,
    ProviderAdapter,
    ProviderError
)
from openbalancer.settings import Settings


class ArtificialProviderLimiter:
    def __init__(self, *, max_concurrent: int = 0, rpm: int = 0) -> None:
        self.max_concurrent = max(0, max_concurrent)
        self.rpm = max(0, rpm)
        self.in_flight = 0
        self.request_times: deque[float] = deque()
        self._lock = threading.Lock()

    async def try_acquire(self) -> tuple[bool, Optional[str], float]:
        with self._lock:
            now = time.monotonic()
            self._prune(now)

            if self.max_concurrent and self.in_flight >= self.max_concurrent:
                return False, f"artificial concurrency limit reached ({self.in_flight}/{self.max_concurrent})", 0.05

            if self.rpm and len(self.request_times) >= self.rpm:
                retry_after = max(0.05, 60 - (now - self.request_times[0])) if self.request_times else 1.0
                return False, f"artificial RPM limit reached ({len(self.request_times)}/{self.rpm})", retry_after

            self.in_flight += 1
            self.request_times.append(now)
            return True, None, 0.0

    async def release(self) -> None:
        with self._lock:
            self.in_flight = max(0, self.in_flight - 1)
            self._prune(time.monotonic())

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            self._prune(time.monotonic())
            return {
                "in_flight": self.in_flight,
                "artificial_max_concurrent": self.max_concurrent,
                "artificial_rpm": self.rpm,
                "artificial_window_used": len(self.request_times),
            }

    def _prune(self, now: float) -> None:
        while self.request_times and now - self.request_times[0] >= 60:
            self.request_times.popleft()


@dataclass
class ProviderState:
    successes: int = 0
    failures: int = 0
    total_failures: int = 0
    latency_ms: Optional[float] = None
    last_error: Optional[str] = None
    cooldown_until: float = 0.0
    limiter: Optional[ArtificialProviderLimiter] = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def failure_rate(self) -> float:
        total = self.successes + self.total_failures
        return self.total_failures / total if total else 0.0


def new_provider_state(name: str, settings: Settings) -> ProviderState:
    state = ProviderState()
    if name == "openrouter":
        state.limiter = ArtificialProviderLimiter(
            max_concurrent=settings.openrouter_artificial_max_concurrent,
            rpm=settings.openrouter_artificial_rpm,
        )
    return state


class LLMRouter:
    def __init__(self, settings: Settings, *, states: Optional[dict[str, ProviderState]] = None) -> None:
        self.settings = settings
        self.providers = self._build_providers(settings)
        self.states = states if states is not None else {}
        for name in self.providers:
            if name not in self.states:
                self.states[name] = new_provider_state(name, settings)

    def _build_providers(self, settings: Settings) -> dict[str, ProviderAdapter]:
        providers: dict[str, ProviderAdapter] = {}
        for definition in PROVIDER_REGISTRY.all():
            adapter_kwargs = {
                "api_key": getattr(settings, definition.api_key_setting),
                "default_model": getattr(settings, definition.default_model_setting),
                "small_model": getattr(settings, definition.small_model_setting),
                "large_model": getattr(settings, definition.large_model_setting),
                "timeout_seconds": settings.request_timeout_seconds,
            }
            if definition.base_url is not None:
                base_url = definition.base_url
                if definition.account_id_setting:
                    account = getattr(settings, definition.account_id_setting) or ""
                    if len(account) != 32 or any(c not in "0123456789abcdefABCDEF" for c in account):
                        adapter_kwargs["api_key"] = None
                    else:
                        base_url = base_url.format(account_id=account)
                adapter_kwargs.update(name=definition.name, base_url=base_url)
            extra_headers = dict(definition.extra_headers)
            if definition.name == "openrouter":
                extra_headers.update(
                    {
                        "HTTP-Referer": settings.openrouter_http_referer,
                        "X-Title": settings.openrouter_app_title,
                    }
                )
            if extra_headers:
                adapter_kwargs["extra_headers"] = extra_headers
            providers[definition.name] = definition.create_adapter(**adapter_kwargs)
        return providers

    def health(self) -> list[ProviderHealth]:
        items: list[ProviderHealth] = []
        for name, provider in self.providers.items():
            state = self.states[name]
            with state.lock:
                remaining = self._cooldown_remaining(name)
                items.append(ProviderHealth(
                    name=name,
                    available=provider.available,
                    healthy=provider.available and remaining <= 0,
                    latency_ms=state.latency_ms,
                    failures=state.failures,
                    total_failures=state.total_failures,
                    successes=state.successes,
                    failure_rate=state.failure_rate,
                    last_error=state.last_error,
                    cooldown_remaining_seconds=remaining,
                    cost_rank=self._cost_rank(name),
                    **(state.limiter.snapshot() if state.limiter else {}),
                ))
        return items

    async def chat(self, request: ChatCompletionRequest) -> ProviderResult:
        errors: dict[str, str] = {}
        telemetry.routing(request)
        attempted_providers: list[str] = []
        non_retryable_providers: set[str] = set()
        deadline = time.monotonic() + self.settings.router_max_wait_seconds

        while True:
            retry_after_options: list[float] = []

            for provider in self._candidate_providers(request):
                if provider.name in non_retryable_providers:
                    continue

                if provider.name not in attempted_providers:
                    attempted_providers.append(provider.name)

                cooldown_remaining = self._cooldown_remaining(provider.name)
                if cooldown_remaining > 0:
                    telemetry.skipped(provider.name, "cooldown")
                    errors[provider.name] = f"{provider.name}: cooling down for {cooldown_remaining:.2f}s"
                    retry_after_options.append(cooldown_remaining)
                    continue

                acquired, reason, retry_after = await self._try_acquire(provider.name)
                if not acquired:
                    telemetry.skipped(provider.name, "limit")
                    errors[provider.name] = f"{provider.name}: {reason}"
                    retry_after_options.append(retry_after)
                    continue

                try:
                    routed = self._request_for_provider(request, provider.name)
                    with telemetry.attempt(provider, routed) as observation:
                        result = await provider.chat(routed)
                        if observation:
                            observation.usage(result.payload.get("usage"))
                    self._mark_success(provider.name, result.latency_ms)
                    return result
                except ProviderError as exc:
                    cooldown_seconds = self._cooldown_seconds_for_error(exc)
                    self._mark_failure(provider.name, exc, cooldown_seconds)
                    errors[provider.name] = f"{provider.name}: {exc}"
                    if self._is_non_retryable_error(exc):
                        non_retryable_providers.add(provider.name)
                    else:
                        retry_after_options.append(self._cooldown_remaining(provider.name))
                finally:
                    await self._release(provider.name)

            remaining = deadline - time.monotonic()
            if remaining <= 0 or not retry_after_options:
                break

            retry_after = self._retry_after(retry_after_options)
            start = time.monotonic()
            await asyncio.sleep(min(retry_after, remaining))
            telemetry.waited(time.monotonic() - start)

        raise ProviderError(
            "router",
            "all providers failed: " + "; ".join(errors.values()),
            502,
            {
                "attempted_providers": attempted_providers,
                "errors": list(errors.values()),
            },
        )

    async def stream_chat(self, request: ChatCompletionRequest) -> AsyncIterator[bytes]:
        errors: list[str] = []
        telemetry.routing(request)
        attempted_providers: list[str] = []
        for provider in self._candidate_providers(request):
            attempted_providers.append(provider.name)
            if not provider.supports_streaming:
                telemetry.skipped(provider.name, "unsupported_stream")
                continue
            remaining = self._cooldown_remaining(provider.name)
            if remaining > 0:
                telemetry.skipped(provider.name, "cooldown")
                errors.append(f"{provider.name}: cooling down for {remaining:.2f}s")
                continue
            acquired, reason, _retry_after = await self._try_acquire(provider.name)
            if not acquired:
                telemetry.skipped(provider.name, "limit")
                errors.append(f"{provider.name}: {reason}")
                continue

            started = time.perf_counter()
            emitted = False
            try:
                routed = self._request_for_provider(request, provider.name)
                with telemetry.attempt(provider, routed) as observation:
                    async for chunk in provider.stream_chat(routed):
                        if observation and not emitted:
                            observation.first_chunk()
                        emitted = True
                        yield chunk
                self._mark_success(provider.name, (time.perf_counter() - started) * 1000)
                return
            except ProviderError as exc:
                self._mark_failure(provider.name, exc, self._cooldown_seconds_for_error(exc))
                if emitted:
                    # Never splice a second model's answer into a partial response.
                    raise
                errors.append(f"{provider.name}: {exc}")
            finally:
                await self._release(provider.name)

        raise ProviderError(
            "router",
            "all streaming providers failed: " + "; ".join(errors),
            502,
            {
                "attempted_providers": attempted_providers,
                "errors": errors,
            },
        )

    def _candidate_providers(self, request: ChatCompletionRequest) -> list[ProviderAdapter]:
        qualified_provider = self._qualified_model_provider(request.model)
        if qualified_provider:
            provider = self.providers.get(qualified_provider)
            return [provider] if provider and provider.available else []

        if request.provider:
            provider = self.providers.get(request.provider)
            return [provider] if provider else []

        ordered_names = [name for name in self.settings.provider_order if name in self.providers]
        if request.routing == "fastest":
            ordered_names.sort(
                key=lambda name: self._latency(name, float("inf")))
        elif request.routing == "cheapest":
            ordered_names.sort(key=self._cheapest_score)
        elif request.routing in {"stable", "slow_and_stable"}:
            ordered_names.sort(key=self._stable_score)
        elif request.routing == "balanced":
            ordered_names.sort(key=self._balanced_score)

        return [
            self.providers[name]
            for name in ordered_names
            if name in self.providers and self.providers[name].available
        ]

    def _qualified_model_provider(self, model: str) -> Optional[str]:
        provider, separator, _model = model.partition("/")
        if separator and provider in self.providers:
            return provider
        return None

    def _request_for_provider(self, request: ChatCompletionRequest, provider: str) -> ChatCompletionRequest:
        prefix = f"{provider}/"
        if request.model.startswith(prefix):
            return request.model_copy(update={"model": request.model[len(prefix):]})
        return request

    def _mark_success(self, provider: str, latency_ms: float) -> None:
        state = self.states[provider]
        with state.lock:
            state.successes += 1
            state.latency_ms = latency_ms
            # A concurrent request may have just imposed a Retry-After deadline.
            if state.cooldown_until <= time.monotonic():
                state.failures = 0
                state.last_error = None
                state.cooldown_until = 0.0

    def _mark_failure(self, provider: str, error: ProviderError, cooldown_seconds: float) -> None:
        state = self.states[provider]
        with state.lock:
            state.failures += 1
            state.total_failures += 1
            # Upstream exception text can contain request data and credentials.
            state.last_error = f"HTTP {error.status_code}" if error.status_code else "Provider error"
            if cooldown_seconds > 0:
                state.cooldown_until = max(state.cooldown_until, time.monotonic() + cooldown_seconds)

    async def _try_acquire(self, provider: str) -> tuple[bool, Optional[str], float]:
        limiter = self.states[provider].limiter
        if not limiter:
            return True, None, 0.0
        return await limiter.try_acquire()

    async def _release(self, provider: str) -> None:
        limiter = self.states[provider].limiter
        if limiter:
            await limiter.release()

    def _cooldown_remaining(self, provider: str) -> float:
        return max(0.0, self.states[provider].cooldown_until - time.monotonic())

    def _retry_after(self, options: list[float]) -> float:
        positive_options = [option for option in options if option > 0]
        if not positive_options:
            return self.settings.router_retry_sleep_seconds
        return max(self.settings.router_retry_sleep_seconds, min(positive_options))

    def _cooldown_seconds_for_error(self, exc: ProviderError) -> float:
        retry_after = self._retry_after_from_message(str(exc))
        if retry_after is not None:
            return retry_after

        message = str(exc).lower()
        if exc.status_code == 429 or "rate limit" in message or "too many requests" in message:
            return self.settings.provider_cooldown_seconds
        if exc.status_code == 503 or "unavailable" in message or "high demand" in message:
            return self.settings.provider_unavailable_cooldown_seconds
        if "queue" in message:
            return self.settings.provider_cooldown_seconds
        if exc.status_code and exc.status_code >= 500:
            return self.settings.provider_cooldown_seconds
        return 0.0

    def _retry_after_from_message(self, message: str) -> Optional[float]:
        match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*s", message, flags=re.IGNORECASE)
        if match:
            return float(match.group(1))
        return None

    def _is_non_retryable_error(self, exc: ProviderError) -> bool:
        if exc.status_code is None:
            return False
        return 400 <= exc.status_code < 500 and exc.status_code != 429

    def _latency(self, provider: str, default: float) -> float:
        latency = self.states[provider].latency_ms
        return default if latency is None else latency

    def _cost_rank(self, provider: str) -> int:
        if not PROVIDER_REGISTRY.contains(provider):
            return 100
        definition = PROVIDER_REGISTRY.get(provider)
        if definition.cost_rank_setting is None:
            return 100
        return getattr(self.settings, definition.cost_rank_setting)

    def _order_index(self, provider: str) -> int:
        try:
            return self.settings.provider_order.index(provider)
        except ValueError:
            return 100

    def _cheapest_score(self, provider: str) -> tuple[float, float, int]:
        return (
            self._cooldown_remaining(provider),
            self._cost_rank(provider),
            self._order_index(provider),
        )

    def _stable_score(self, provider: str) -> tuple[float, float, int, float, int]:
        return (
            self._cooldown_remaining(provider),
            self.states[provider].failure_rate,
            self.states[provider].failures,
            self._latency(provider, 0.0),
            self._order_index(provider),
        )

    def _balanced_score(self, provider: str) -> tuple[float, float, float, int, int]:
        latency = self._latency(provider, 1000.0)
        return (
            self._cooldown_remaining(provider),
            self.states[provider].failure_rate,
            latency / 1000.0,
            self._cost_rank(provider),
            self._order_index(provider),
        )
