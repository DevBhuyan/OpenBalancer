import asyncio
import json

import httpx
import pytest

from openbalancer.auth.db import DatabaseManager
from openbalancer.auth.keygen import hash_api_key
from openbalancer.auth.sync_providers import add_providers
from openbalancer.models import ChatCompletionRequest
from openbalancer.providers import PROVIDER_REGISTRY, ProviderError
from openbalancer.routers.dashboard import ProviderCredentialsRequest, credential_values
from openbalancer.settings import Settings
from openbalancer.user_router import router_for_credentials


@pytest.mark.parametrize("name", ["nvidia", "mistral", "siliconflow", "anthropic", "cohere", "cloudflare"])
def test_provider_chat_and_stream(name, monkeypatch):
    item = PROVIDER_REGISTRY.get(name)
    credentials = {item.api_key_setting: "test"}
    if item.account_id_setting:
        credentials[item.account_id_setting] = "a" * 32
    values = credential_values(ProviderCredentialsRequest(**credentials))
    provider = router_for_credentials(values, Settings()).providers[name]
    assert provider.available
    url = item.base_url.format(account_id="a" * 32)

    def handle(request):
        assert request.headers["Authorization"] == "Bearer test"
        if request.method == "GET":
            assert str(request.url) == url + "/models"
            return httpx.Response(404)
        assert str(request.url) == url + "/chat/completions"
        data = json.loads(request.content)
        assert data["model"] == item.default_model
        assert data["max_tokens"] == 8 and "max_completion_tokens" not in data
        if data["stream"]:
            return httpx.Response(200, content=b"data: [DONE]\n\n")
        return httpx.Response(200, json={"choices": []})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))

    async def check():
        request = ChatCompletionRequest(messages=[], max_completion_tokens=8)
        assert (await provider.chat(request)).provider == name
        assert [part async for part in provider.stream_chat(request)] == [b"data: [DONE]\n\n"]
        with pytest.raises(ProviderError):
            await provider.list_models()

    asyncio.run(check())


def test_cloudflare_account_is_scoped():
    base = Settings(cloudflare_account_id="a" * 32)
    for account in (None, "../invalid"):
        keys = {"CLOUDFLARE_API_TOKEN": "user", "CLOUDFLARE_ACCOUNT_ID": account}
        assert not router_for_credentials(keys, base).providers["cloudflare"].available


def test_sync_preserves_other_credentials():
    db = DatabaseManager("sqlite:///:memory:")
    db.initialize()
    settings = Settings(openbalancer_api_key="test", nvidia_api_key="new")
    key = hash_api_key("test")
    db.create_key("id", key, {"GROQ_API_KEY": "existing"})
    add_providers(db, settings, ["nvidia"])
    with pytest.raises(ValueError, match="overwrite"):
        add_providers(db, settings, ["nvidia"])
    assert json.loads(db.get_key_by_hash(key).provider_credentials) == {
        "GROQ_API_KEY": "existing", "NVIDIA_API_KEY": "new"
    }
