"""Private installation secrets. Never place these files in the image."""
from __future__ import annotations

import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable


def load_or_create(path: Path, generate: Callable[[], bytes]) -> bytes:
    """Publish a fully written owner-only file, even with concurrent workers."""
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(generate())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp.name)
    return path.read_bytes().strip()


def signing_secret() -> str:
    from openbalancer.settings import get_settings

    settings = get_settings()
    if settings.jwt_secret is not None:
        return settings.jwt_secret.get_secret_value()
    secret = load_or_create(
        Path(".data/session.key"), lambda: secrets.token_hex(32).encode()
    ).decode()
    if len(secret) < 32:
        raise ValueError("Invalid session signing key in .data/session.key")
    return secret
