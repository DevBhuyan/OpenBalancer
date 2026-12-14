"""Authenticated encryption for recoverable API keys and provider credentials."""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text, inspect, text
from sqlalchemy.types import TypeDecorator

from openbalancer.auth.secrets import load_or_create


class CredentialText(TypeDecorator):
    """Use the owning engine's cipher for both ORM and Core queries."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        cipher = dialect.openbalancer_cipher
        if value is None or cipher is None:
            return value
        return cipher.encrypt(value.encode()).decode()

    def process_result_value(self, value, dialect):
        cipher = dialect.openbalancer_cipher
        if value is None or cipher is None:
            return value
        return cipher.decrypt(value.encode()).decode()


def configure_storage(engine, configured_key: Optional[str], existing: bool) -> None:
    """Enable new SQLite installs automatically. Upgrade legacy rows only on opt-in."""
    engine.dialect.openbalancer_cipher = None
    sqlite = engine.dialect.name == "sqlite"
    database = engine.url.database
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS credential_storage "
            "(id INTEGER PRIMARY KEY, verifier TEXT NOT NULL)"
        ))
        verifier = conn.scalar(text("SELECT verifier FROM credential_storage WHERE id = 1"))
        key = configured_key
        if key is None and sqlite:
            if not database or database == ":memory:":
                key = Fernet.generate_key()
            else:
                path = Path(database + ".key")
                if not existing or (verifier and path.exists()):
                    key = load_or_create(path, Fernet.generate_key)
        if key is None:
            if verifier:
                raise ValueError("Restore the original credential encryption key")
            warnings.warn(
                "Credential storage is unencrypted. Back up your database and configure "
                "OPENBALANCER_CREDENTIAL_KEY to enable encryption.", RuntimeWarning
            )
            return

        cipher = Fernet(key)
        if verifier:
            try:
                if cipher.decrypt(verifier.encode()) != b"openbalancer":
                    raise ValueError("Unexpected credential verifier")
            except InvalidToken:
                raise ValueError("Incorrect credential encryption key") from None
        else:
            if not sqlite:
                columns = inspect(conn).get_columns("user_api_keys")
                if any(c["name"] == "openbalancer_api_key" and
                       getattr(c["type"], "length", None) for c in columns):
                    conn.execute(text(
                        "ALTER TABLE user_api_keys ALTER COLUMN openbalancer_api_key TYPE TEXT"
                    ))
            for table, field in (
                ("api_keys", "provider_credentials"),
                ("user_api_keys", "provider_credentials"),
                ("user_api_keys", "openbalancer_api_key"),
            ):
                rows = conn.execute(text(
                    f"SELECT id, {field} FROM {table} WHERE {field} IS NOT NULL"
                )).all()
                for row_id, value in rows:
                    conn.execute(
                        text(f"UPDATE {table} SET {field} = :value WHERE id = :id"),
                        {"id": row_id, "value": cipher.encrypt(value.encode()).decode()},
                    )
            conn.execute(
                text("INSERT INTO credential_storage (id, verifier) VALUES (1, :value)"),
                {"value": cipher.encrypt(b"openbalancer").decode()},
            )
        engine.dialect.openbalancer_cipher = cipher
