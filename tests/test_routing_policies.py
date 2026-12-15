from openbalancer.models import ChatCompletionRequest
from openbalancer.providers import PROVIDER_REGISTRY, ProviderDefinition, ProviderError
from openbalancer.router import LLMRouter
from openbalancer.settings import Settings


def test_fastest_policy_prefers_lowest_observed_latency():
    router = LLMRouter(
        Settings(
            groq_api_key="test",
            openrouter_api_key="test",
            cerebras_api_key="test",
            gemini_api_key="test",
            hf_api_key="test",
        )
    )
    router.states["openrouter"].latency_ms = 900
    router.states["groq"].latency_ms = 100
    router.states["huggingface"].latency_ms = 500

    providers = router._candidate_providers(ChatCompletionRequest(messages=[], routing="fastest"))

    assert providers[0].name == "groq"


def test_cheapest_policy_prefers_lowest_cost_rank():
    router = LLMRouter(
        Settings(
            provider_order=["openrouter", "groq", "huggingface"],
            openrouter_cost_rank=10,
            groq_cost_rank=1,
            hf_cost_rank=2,
            groq_api_key="test",
            openrouter_api_key="test",
            hf_api_key="test",
        )
    )

    providers = router._candidate_providers(ChatCompletionRequest(messages=[], routing="cheapest"))

    assert [provider.name for provider in providers[:3]] == ["groq", "huggingface", "openrouter"]


def test_cost_rank_uses_setting_named_by_provider_definition(monkeypatch):
    original = PROVIDER_REGISTRY.get("groq")
    replacement = ProviderDefinition(
        name=original.name,
        display_name=original.display_name,
        adapter_factory=original.adapter_factory,
        credential_id=original.credential_id,
        api_key_setting=original.api_key_setting,
        default_model_setting=original.default_model_setting,
        small_model_setting=original.small_model_setting,
        large_model_setting=original.large_model_setting,
        base_url=original.base_url,
        default_model=original.default_model,
        small_model=original.small_model,
        large_model=original.large_model,
        cost_rank_setting="openrouter_cost_rank",
    )
    monkeypatch.setattr(
        PROVIDER_REGISTRY,
        "_definitions",
        {definition.name: replacement if definition.name == "groq" else definition
         for definition in PROVIDER_REGISTRY.all()},
    )
    router = LLMRouter(Settings(groq_cost_rank=1, openrouter_cost_rank=7))

    assert router._cost_rank("groq") == 7


def test_stable_policy_prefers_lower_failure_rate():
    router = LLMRouter(
        Settings(
            provider_order=["openrouter", "groq"],
            groq_api_key="test",
            openrouter_api_key="test",
        )
    )
    router.states["openrouter"].successes = 1
    router.states["openrouter"].total_failures = 9
    router.states["openrouter"].failures = 2
    router.states["groq"].successes = 10
    router.states["groq"].total_failures = 1

    providers = router._candidate_providers(ChatCompletionRequest(messages=[], routing="stable"))

    assert providers[0].name == "groq"


def test_non_retryable_client_provider_errors_are_detected():
    router = LLMRouter(Settings(openrouter_api_key="test"))

    assert router._is_non_retryable_error(ProviderError("openrouter", "bad model", 400)) is True
    assert router._is_non_retryable_error(ProviderError("openrouter", "rate limited", 429)) is False
    assert router._is_non_retryable_error(ProviderError("openrouter", "unavailable", 503)) is False
