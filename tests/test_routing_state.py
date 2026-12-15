import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from openbalancer import user_router
from openbalancer.app import router_for_auth
from openbalancer.models import ChatCompletionRequest, ProviderResult
from openbalancer.providers import ProviderError
from openbalancer.settings import Settings
from openbalancer.user_router import ProviderStateStore, router_for_credentials


@pytest.fixture(autouse=True)
def isolated_store(monkeypatch):
    monkeypatch.setattr(user_router, "_store", ProviderStateStore())


def test_history_survives_requests_but_is_scoped_to_owner_and_provider_key():
    creds = {"GROQ_API_KEY": "first", "OPENROUTER_API_KEY": "other"}
    auth = {"user_id": "a", "provider_credentials": creds}
    request = ChatCompletionRequest(messages=[], provider="groq")
    first = router_for_auth(auth)
    first.providers["groq"].chat = AsyncMock(return_value=ProviderResult(
        provider="groq", payload={}, latency_ms=42,
    ))
    asyncio.run(first.chat(request))
    creds["OPENROUTER_API_KEY"] = "changed"
    second = router_for_auth(auth)
    assert first.providers["groq"] is not second.providers["groq"]
    assert second.states["groq"].successes == 1
    assert second.states["groq"].latency_ms == 42
    assert second._candidate_providers(ChatCompletionRequest(messages=[], routing="fastest"))[0].name == "groq"
    assert router_for_auth({**auth, "user_id": "b"}).states["groq"].successes == 0
    creds["GROQ_API_KEY"] = "rotated"
    assert router_for_auth(auth).states["groq"].successes == 0


def test_shared_cooldown_applies_to_streams_and_dashboard():
    creds = {"GROQ_API_KEY": "first", "OPENROUTER_API_KEY": "other"}
    settings = Settings(router_max_wait_seconds=0, provider_cooldown_seconds=60)

    def router():
        return router_for_credentials(creds, settings, scope="user:a")

    first = router()
    first.providers["groq"].chat = AsyncMock(side_effect=ProviderError("groq", "private data", 429))
    with pytest.raises(ProviderError):
        asyncio.run(first.chat(ChatCompletionRequest(messages=[], provider="groq")))
    second = router()
    health = next(item for item in second.health() if item.name == "groq")
    assert not health.healthy and health.total_failures == 1
    assert health.last_error == "HTTP 429"
    second.providers["groq"].stream_chat = Mock(side_effect=AssertionError("cooling down"))

    async def collect():
        return [chunk async for chunk in second.stream_chat(ChatCompletionRequest(messages=[], provider="groq"))]

    with pytest.raises(ProviderError, match="cooling down"):
        asyncio.run(collect())


def test_concurrent_limit_and_rpm_survive_router_recreation():
    settings = Settings(openrouter_artificial_max_concurrent=1, openrouter_artificial_rpm=1)

    def router(key):
        return router_for_credentials({"OPENROUTER_API_KEY": key}, settings)

    async def exercise():
        first = router("key")
        assert (await first._try_acquire("openrouter"))[0]
        assert "concurrency" in (await router("key")._try_acquire("openrouter"))[1]
        assert (await router("other")._try_acquire("openrouter"))[0]
        await first._release("openrouter")
        assert "RPM" in (await router("key")._try_acquire("openrouter"))[1]

    asyncio.run(exercise())


def test_cache_churn_does_not_duplicate_live_state(monkeypatch):
    monkeypatch.setattr(user_router, "_store", ProviderStateStore(capacity=1))
    first = router_for_credentials({"GROQ_API_KEY": "first"})
    router_for_credentials({"GROQ_API_KEY": "other"})
    second = router_for_credentials({"GROQ_API_KEY": "first"})
    assert second.states["groq"] is first.states["groq"]


def test_stream_elapsed_time_and_partial_failure(monkeypatch):
    creds = {"OPENROUTER_API_KEY": "test", "GROQ_API_KEY": "other"}
    settings = Settings(provider_order=["openrouter", "groq"])
    router = router_for_credentials(creds, settings)
    request = ChatCompletionRequest(messages=[], stream=True)
    clock = Mock(side_effect=[10, 10.25, 20])
    monkeypatch.setattr("openbalancer.router.time.perf_counter", clock)

    async def stream(_request):
        yield b"first"

    async def broken(_request):
        yield b"partial"
        raise ProviderError("openrouter", "interrupted", 503)

    async def exercise():
        router.providers["openrouter"].stream_chat = stream
        assert [chunk async for chunk in router.stream_chat(request)] == [b"first"]
        second = router_for_credentials(creds, settings)
        assert second.states["openrouter"].latency_ms == 250
        second.providers["openrouter"].stream_chat = broken
        second.providers["groq"].stream_chat = Mock(side_effect=AssertionError("second answer"))
        with pytest.raises(ProviderError, match="interrupted"):
            async for chunk in second.stream_chat(request):
                assert chunk == b"partial"
        assert second.states["openrouter"].limiter.snapshot()["in_flight"] == 0

    asyncio.run(exercise())


def test_account_isolation_and_overlapping_requests():
    creds = {"CLOUDFLARE_API_TOKEN": "shared-token", "CLOUDFLARE_ACCOUNT_ID": "a" * 32}
    first = router_for_credentials(creds)
    second = router_for_credentials(creds)
    error = ProviderError("cloudflare", "rate limit", 429)
    first._mark_failure("cloudflare", error, 60)
    deadline = first.states["cloudflare"].cooldown_until
    second._mark_failure("cloudflare", error, 2)
    second._mark_success("cloudflare", 123)
    assert first.states["cloudflare"].cooldown_until == deadline
    assert first.states["cloudflare"].total_failures == 2
    creds["CLOUDFLARE_ACCOUNT_ID"] = "b" * 32
    assert router_for_credentials(creds)._cooldown_remaining("cloudflare") == 0
