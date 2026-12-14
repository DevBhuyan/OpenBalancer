"""Bootstrap module for auto-generating API keys on startup."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Optional

from openbalancer.auth.db import DatabaseManager
from openbalancer.auth.keygen import generate_api_key, hash_api_key
from openbalancer.providers import PROVIDER_REGISTRY


def get_provider_credentials_from_env() -> dict[str, str]:
    """Extract all provider API credentials from environment variables.
    
    Returns:
        Dict mapping env var names to their values for all configured providers
    """
    credentials = {}
    for definition in PROVIDER_REGISTRY.all():
        for credential in definition.credential_fields.values():
            value = os.environ.get(credential)
            if value:
                credentials[credential] = value
    return credentials


def bootstrap_api_key(
    db_manager: DatabaseManager,
    env_file_path: Optional[str] = None
) -> tuple[str, str]:
    """Bootstrap the OpenBalancer API key system on startup.
    
    If an API key already exists in the database, returns that key.
    If not, generates a new key and stores it in the database and .env file.
    
    Args:
        db_manager: Initialized DatabaseManager instance
        env_file_path: Path to .env file (default: .env in current directory)
        
    Returns:
        Tuple of (plaintext_api_key, key_id)
    """
    if env_file_path is None:
        env_file_path = ".env"
    
    # Check if there's already an API key in .env
    existing_key = _read_env_var("OPENBALANCER_API_KEY", env_file_path)
    if existing_key:
        # Verify it exists in database
        key_hash = hash_api_key(existing_key)
        existing_record = db_manager.get_key_by_hash(key_hash)
        if existing_record:
            return existing_key, existing_record.id
    
    # No existing key - generate a new one
    new_key = generate_api_key()
    key_id = str(uuid.uuid4())
    key_hash = hash_api_key(new_key)
    
    # Get current provider credentials from environment
    credentials = get_provider_credentials_from_env()
    
    if not credentials:
        print("⚠ Warning: No provider API keys found in environment variables")
        print("  Make sure to set: GROQ_API_KEY, OPENROUTER_API_KEY, etc.")
    
    # Store in database
    db_manager.create_key(
        key_id=key_id,
        key_hash=key_hash,
        provider_credentials=credentials,
        description="Default API key - auto-generated on startup"
    )
    
    _write_env_var("OPENBALANCER_API_KEY", new_key, env_file_path)
    print(f"OpenBalancer API key saved to {env_file_path}")

    return new_key, key_id


def _read_env_var(var_name: str, env_file_path: str) -> Optional[str]:
    """Read a variable value from .env file.
    
    Args:
        var_name: Name of the environment variable
        env_file_path: Path to .env file
        
    Returns:
        Value of the variable or None if not found
    """
    env_path = Path(env_file_path)
    if not env_path.exists():
        return None
    
    content = env_path.read_text()
    for line in content.split("\n"):
        line = line.strip()
        if line.startswith(f"{var_name}="):
            return line.split("=", 1)[1].strip()
    
    return None


def _write_env_var(var_name: str, value: str, env_file_path: str) -> None:
    """Write or update a variable in .env file.
    
    Args:
        var_name: Name of the environment variable
        value: Value to set
        env_file_path: Path to .env file
    """
    env_path = Path(env_file_path)
    
    # Read existing content
    if env_path.exists():
        content = env_path.read_text()
    else:
        content = ""
    
    lines = content.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{var_name}="):
            lines[i] = f"{var_name}={value}"
            break
    else:
        lines.append(f"{var_name}={value}")

    # Create new files privately and restrict existing files before writing secrets.
    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as stream:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        stream.write("\n".join(lines) + "\n")
        stream.truncate()
