"""Explicitly add selected providers to the configured bootstrap key."""

import argparse
import json

from openbalancer.auth.db import APIKeyRecord, DatabaseManager
from openbalancer.auth.keygen import hash_api_key
from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.settings import get_settings


def add_providers(db, settings, names):
    if not settings.openbalancer_api_key:
        raise ValueError("OPENBALANCER_API_KEY is required")
    with db.get_session() as session, session.begin():
        record = session.query(APIKeyRecord).filter_by(
            key_hash=hash_api_key(settings.openbalancer_api_key), enabled="Y"
        ).with_for_update().one_or_none()
        if not record:
            raise ValueError("Active bootstrap key not found")
        credentials = json.loads(record.provider_credentials)
        for name in names:
            definition = PROVIDER_REGISTRY.get(name)
            fields = definition.credential_fields
            if any(credentials.get(key) for key in fields.values()):
                raise ValueError(f"{name} already has credentials, refusing to overwrite")
            for field, key in fields.items():
                value = getattr(settings, field)
                if not value:
                    raise ValueError(f"Missing {key}")
                credentials[key] = value
        record.provider_credentials = json.dumps(credentials)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("providers", nargs="+", choices=[d.name for d in PROVIDER_REGISTRY.all()])
    args = parser.parse_args()
    settings = get_settings()
    db = DatabaseManager.from_settings(settings)
    db.initialize()
    add_providers(db, settings, args.providers)
    print("Added providers. Restart OpenBalancer to clear cached credentials.")


if __name__ == "__main__":
    main()
