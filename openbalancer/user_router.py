"""Keep adapters request-local and share only credential-scoped routing state."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from weakref import WeakValueDictionary

from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.router import LLMRouter, ProviderState, new_provider_state
from openbalancer.settings import Settings, get_settings


class ProviderStateStore:
    """Per-worker LRU. Live routers keep their state even during cache churn."""

    def __init__(self, capacity: int = 4096):
        self.capacity = capacity
        self._recent: OrderedDict[bytes, ProviderState] = OrderedDict()
        self._live: WeakValueDictionary[bytes, ProviderState] = WeakValueDictionary()
        self._lock = threading.Lock()

    def get(self, scope: str, name: str, credentials: list, settings: Settings) -> ProviderState:
        # Do not retain adapters, settings, or plaintext credentials in the cache.
        identity = [scope, name, credentials]
        if name == "openrouter":
            identity.extend([settings.openrouter_artificial_max_concurrent,
                             settings.openrouter_artificial_rpm])
        key = hashlib.sha256(json.dumps(identity).encode()).digest()
        with self._lock:
            state = self._live.get(key)
            if state is None:
                state = new_provider_state(name, settings)
                self._live[key] = state
            self._recent[key] = state
            self._recent.move_to_end(key)
            if len(self._recent) > self.capacity:
                self._recent.popitem(last=False)
            return state


_store = ProviderStateStore()


def router_for_credentials(
    provider_credentials: dict[str, str] | None,
    settings: Settings | None = None,
    *,
    scope: str = "server",
) -> LLMRouter:
    """Share observations for the same owner, provider and credential fields."""
    base = settings or get_settings()
    effective = base.model_copy() if provider_credentials else base
    states = {}
    for definition in PROVIDER_REGISTRY.all():
        fields = definition.credential_fields
        if provider_credentials:
            for field, credential in fields.items():
                setattr(effective, field, provider_credentials.get(credential))
        if getattr(effective, definition.api_key_setting):
            values = [getattr(effective, field) for field in fields]
            states[definition.name] = _store.get(scope, definition.name, values, effective)
    return LLMRouter(effective, states=states)
