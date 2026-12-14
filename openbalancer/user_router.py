"""Build an LLMRouter scoped to a user's provider credentials."""

from __future__ import annotations

from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.router import LLMRouter
from openbalancer.settings import Settings, get_settings


def router_for_credentials(
    provider_credentials: dict[str, str] | None,
    settings: Settings | None = None,
) -> LLMRouter:
    """Return an LLMRouter using the given provider credentials."""
    base_settings = settings or get_settings()
    if not provider_credentials:
        return LLMRouter(base_settings)

    request_settings = base_settings.model_copy()
    for definition in PROVIDER_REGISTRY.all():
        for field, credential in definition.credential_fields.items():
            setattr(request_settings, field, provider_credentials.get(credential))
    return LLMRouter(request_settings)
