from typing import Optional

from openbalancer.providers import (
    OpenAICompatibleProvider,
    PROVIDER_REGISTRY,
    ProviderDefinition,
)
from openbalancer.settings import Settings
from openbalancer.user_router import router_for_credentials


class ExtendedSettings(Settings):
    test_provider_api_key: Optional[str] = None


def test_existing_provider_credentials_are_injected_from_registry():
    settings = Settings(
        groq_api_key="base-groq",
        openrouter_api_key="base-openrouter",
        cerebras_api_key="base-cerebras",
        gemini_api_key="base-gemini",
        hf_api_key="base-hf",
    )

    router = router_for_credentials(
        {
            "GROQ_API_KEY": "user-groq",
            "OPENROUTER_API_KEY": "user-openrouter",
            "CEREBRAS_API_KEY": "user-cerebras",
            "GEMINI_API_KEY": "user-gemini",
            "HF_API_KEY": "user-hf",
        },
        settings,
    )

    assert router.providers["groq"].api_key == "user-groq"
    assert router.providers["openrouter"].api_key == "user-openrouter"
    assert router.providers["cerebras"].api_key == "user-cerebras"
    assert router.providers["gemini"].api_key == "user-gemini"
    assert router.providers["huggingface"].api_key == "user-hf"
    assert settings.groq_api_key == "base-groq"


def test_missing_credentials_clear_provider_keys_for_nonempty_mapping():
    settings = Settings(groq_api_key="base-groq", openrouter_api_key="base-openrouter")

    router = router_for_credentials({"GROQ_API_KEY": "user-groq"}, settings)

    assert router.providers["groq"].api_key == "user-groq"
    assert router.providers["openrouter"].api_key is None
    assert router.providers["cerebras"].api_key is None
    assert router.providers["gemini"].api_key is None
    assert router.providers["huggingface"].api_key is None


def test_empty_credentials_preserve_base_settings_behavior():
    settings = Settings(groq_api_key="base-groq")

    router = router_for_credentials({}, settings)

    assert router.providers["groq"].api_key == "base-groq"


def test_new_registered_provider_receives_credential_without_special_case(monkeypatch):
    definition = ProviderDefinition(
        name="test-provider",
        display_name="Test Provider",
        adapter_factory=OpenAICompatibleProvider,
        credential_id="TEST_PROVIDER_TOKEN",
        api_key_setting="test_provider_api_key",
        default_model_setting="groq_model",
        small_model_setting="groq_small_model",
        large_model_setting="groq_large_model",
        base_url="https://test-provider.example/v1",
        default_model="test-model",
    )
    definitions = {item.name: item for item in PROVIDER_REGISTRY.all()}
    definitions[definition.name] = definition
    monkeypatch.setattr(PROVIDER_REGISTRY, "_definitions", definitions)
    settings = ExtendedSettings()

    router = router_for_credentials({"TEST_PROVIDER_TOKEN": "user-token"}, settings)

    assert router.providers["test-provider"].api_key == "user-token"
