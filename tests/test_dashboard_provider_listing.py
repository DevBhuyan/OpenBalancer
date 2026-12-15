import asyncio
from types import SimpleNamespace

from openbalancer.providers import PROVIDER_REGISTRY, ProviderDefinition
from openbalancer.routers import dashboard


class FakeDatabase:
    def __init__(self, provider_credentials="{}"):
        self.provider_credentials = provider_credentials

    def get_user_api_keys(self, _user_id):
        if not self.provider_credentials:
            return []
        return [SimpleNamespace(provider_credentials=self.provider_credentials)]


class FakeProviderRouter:
    def health(self):
        return [
            SimpleNamespace(name="groq", healthy=True),
            SimpleNamespace(name="openrouter", healthy=False),
        ]


def test_get_providers_preserves_response_shape_order_and_credentials(monkeypatch):
    monkeypatch.setattr(dashboard, "router_for_credentials", lambda _credentials, *, scope: FakeProviderRouter())
    user = SimpleNamespace(id="user-1")
    db = FakeDatabase('{"GROQ_API_KEY": "groq-key", "GEMINI_API_KEY": "gemini-key"}')

    providers = asyncio.run(dashboard.get_providers(current_user=user, db=db))

    assert [p.name for p in providers[5:]] == [
        "nvidia", "mistral", "siliconflow", "anthropic", "cohere", "cloudflare"
    ]
    assert [provider.model_dump() for provider in providers[:5]] == [
        {"name": "groq", "display_name": "Groq", "has_api_key": True, "healthy": True},
        {"name": "openrouter", "display_name": "OpenRouter", "has_api_key": False, "healthy": False},
        {"name": "cerebras", "display_name": "Cerebras", "has_api_key": False, "healthy": None},
        {"name": "gemini", "display_name": "Google Gemini", "has_api_key": True, "healthy": None},
        {"name": "huggingface", "display_name": "Hugging Face", "has_api_key": False, "healthy": None},
    ]


def test_get_providers_includes_temporarily_registered_definition(monkeypatch):
    definition = ProviderDefinition(
        name="test-provider",
        display_name="Test Provider",
        adapter_factory=PROVIDER_REGISTRY.get("groq").adapter_factory,
        credential_id="TEST_PROVIDER_KEY",
        api_key_setting="groq_api_key",
        default_model_setting="groq_model",
        small_model_setting="groq_small_model",
        large_model_setting="groq_large_model",
        base_url="https://test-provider.example/v1",
        default_model="test-model",
    )
    definitions = {item.name: item for item in PROVIDER_REGISTRY.all()}
    definitions[definition.name] = definition
    monkeypatch.setattr(PROVIDER_REGISTRY, "_definitions", definitions)
    monkeypatch.setattr(dashboard, "router_for_credentials", lambda _credentials, *, scope: FakeProviderRouter())

    providers = asyncio.run(
        dashboard.get_providers(
            current_user=SimpleNamespace(id="user-1"),
            db=FakeDatabase('{"TEST_PROVIDER_KEY": "test-key"}'),
        )
    )

    assert providers[-1].model_dump() == {
        "name": "test-provider",
        "display_name": "Test Provider",
        "has_api_key": True,
        "healthy": None,
    }
    assert dashboard._available_providers()["test-provider"] == {
        "display_name": "Test Provider",
        "env_var": "TEST_PROVIDER_KEY",
    }
