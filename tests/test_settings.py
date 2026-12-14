import pytest

from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.settings import Settings


@pytest.fixture
def quickstart(tmp_path, monkeypatch):
    # Isolate both the .env lookup and the quickstart files from local credentials.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("openbalancer.settings.QUICKSTART_DIR", tmp_path)
    for provider in PROVIDER_REGISTRY.all():
        for credential in provider.credential_fields.values():
            monkeypatch.delenv(credential, raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    return tmp_path


def test_quickstart_defaults_load_available_keys(quickstart):
    account = "a" * 32
    files = {
        "groq_api_key": "groq-test\n",
        "openrouter_api_key": "openrouter-test",
        "cerebras_quickstart_curl": "Authorization: Bearer csk-test",
        "gemini_quickstart_curl": "X-goog-api-key: gemini-test",
        "hf_api_key": "hf-test",
        "nvidia_quickstart.py": 'api_key = "nvapi-test"',
        "mistral_api_key": "mistral-test",
        "siliconflow_api_key": "siliconflow-test",
        "claude_api_key": "anthropic-test",
        "cohere_curl": "Authorization: Bearer cohere-test",
        "cloudflare_curl": f"curl /accounts/{account}/ai/v1 -H 'Authorization: Bearer cf-test'",
    }
    for filename, content in files.items():
        (quickstart / filename).write_text(content, encoding="utf-8")

    settings = Settings.with_quickstart_defaults()

    assert settings.groq_api_key == "groq-test"
    assert settings.openrouter_api_key == "openrouter-test"
    assert settings.cerebras_api_key == "csk-test"
    assert settings.gemini_api_key == "gemini-test"
    assert settings.hf_api_key == "hf-test"
    assert settings.nvidia_api_key == "nvapi-test"
    assert settings.mistral_api_key == "mistral-test"
    assert settings.siliconflow_api_key == "siliconflow-test"
    assert settings.anthropic_api_key == "anthropic-test"
    assert settings.cohere_api_key == "cohere-test"
    assert settings.cloudflare_api_token == "cf-test"
    assert settings.cloudflare_account_id == account


def test_environment_credentials_override_quickstart_files(quickstart, monkeypatch):
    (quickstart / "hf_api_key").write_text("from-file", encoding="utf-8")
    monkeypatch.setenv("HF_TOKEN", "from-env")
    assert Settings.with_quickstart_defaults().hf_api_key == "from-env"
    monkeypatch.setenv("HF_API_KEY", "explicit")
    assert Settings.with_quickstart_defaults().hf_api_key == "explicit"
