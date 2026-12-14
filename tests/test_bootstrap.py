from openbalancer.auth.bootstrap import get_provider_credentials_from_env
from openbalancer.providers import PROVIDER_REGISTRY, ProviderDefinition


def _clear_provider_environment(monkeypatch):
    for definition in PROVIDER_REGISTRY.all():
        for credential in definition.credential_fields.values():
            monkeypatch.delenv(credential, raising=False)


def test_environment_credentials_include_all_existing_provider_ids(monkeypatch):
    _clear_provider_environment(monkeypatch)
    expected = {
        "GROQ_API_KEY": "groq-value",
        "OPENROUTER_API_KEY": "openrouter-value",
        "CEREBRAS_API_KEY": "cerebras-value",
        "GEMINI_API_KEY": "gemini-value",
        "HF_API_KEY": "hf-value",
        "NVIDIA_API_KEY": "nvidia-value",
        "MISTRAL_API_KEY": "mistral-value",
        "SILICONFLOW_API_KEY": "siliconflow-value",
        "ANTHROPIC_API_KEY": "anthropic-value",
        "COHERE_API_KEY": "cohere-value",
        "CLOUDFLARE_API_TOKEN": "cloudflare-value",
        "CLOUDFLARE_ACCOUNT_ID": "a" * 32,
    }
    for credential_id, value in expected.items():
        monkeypatch.setenv(credential_id, value)

    assert get_provider_credentials_from_env() == expected


def test_missing_and_empty_environment_credentials_are_omitted(monkeypatch):
    _clear_provider_environment(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-value")

    assert get_provider_credentials_from_env() == {"GEMINI_API_KEY": "gemini-value"}


def test_environment_credentials_include_temporarily_registered_provider(monkeypatch):
    _clear_provider_environment(monkeypatch)
    definition = ProviderDefinition(
        name="test-provider",
        display_name="Test Provider",
        adapter_factory=PROVIDER_REGISTRY.get("groq").adapter_factory,
        credential_id="TEST_PROVIDER_API_KEY",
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
    monkeypatch.setenv(definition.credential_id, "test-provider-value")

    assert get_provider_credentials_from_env() == {
        definition.credential_id: "test-provider-value"
    }
