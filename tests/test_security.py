import os
import sqlite3

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from openbalancer.app import app
from openbalancer.auth.bootstrap import bootstrap_api_key
from openbalancer.auth.db import Base, DatabaseManager
from openbalancer.auth.exceptions import DatabaseError
from openbalancer.auth.keygen import hash_api_key
from openbalancer.auth.user_auth import JWTHandler
from openbalancer.settings import Settings


def test_private_bootstrap_and_restart(tmp_path, capsys):
    url = f"sqlite:///{tmp_path}/auth.db"
    env = tmp_path / ".env"
    env.write_text("KEEP=unchanged\n")
    db = DatabaseManager(url)
    db.initialize()
    key, key_id = bootstrap_api_key(db, str(env))
    assert key in env.read_text() and "KEEP=unchanged" in env.read_text()
    db.engine.dispose()
    restarted = DatabaseManager(url)
    restarted.initialize()
    assert bootstrap_api_key(restarted, str(env)) == (key, key_id)
    assert key not in capsys.readouterr().out
    if os.name == "posix":
        for path in (env, tmp_path / "auth.db.key"):
            assert path.stat().st_mode & 0o077 == 0
    restarted.engine.dispose()


def test_sqlite_ciphertext_and_key_loss(tmp_path):
    path = tmp_path / "state.db"
    url = f"sqlite:///{path}"
    db = DatabaseManager(url)
    db.initialize()
    db.create_user_api_key("id", "user", hash_api_key("example"), {"api": "test-secret"}, "example")
    db.create_key("admin", hash_api_key("admin"), {"api": "admin-secret"})
    db.engine.dispose()
    with sqlite3.connect(path) as raw:
        provider, gateway = raw.execute(
            "SELECT provider_credentials, openbalancer_api_key FROM user_api_keys"
        ).fetchone()
        assert "test-secret" not in provider and gateway != "example"
        assert "admin-secret" not in raw.execute("SELECT provider_credentials FROM api_keys").fetchone()[0]
    with pytest.raises(DatabaseError, match="Incorrect credential"):
        DatabaseManager(url, Fernet.generate_key().decode()).initialize()
    (tmp_path / "state.db.key").unlink()
    with pytest.raises(DatabaseError, match="Restore the original"):
        DatabaseManager(url).initialize()
    assert not (tmp_path / "state.db.key").exists()


def test_legacy_upgrade_requires_opt_in_and_preserves_keys(tmp_path):
    path = tmp_path / "legacy.db"
    url = f"sqlite:///{path}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    db = DatabaseManager(url)
    with pytest.warns(RuntimeWarning, match="unencrypted"):
        db.initialize()
    db.create_key("admin", hash_api_key("admin"), {"api": "original"})
    db.create_user_api_key("id", "user", hash_api_key("gateway"), {"api": "user-secret"}, "gateway")
    db.engine.dispose()

    key = Fernet.generate_key().decode()
    for _ in range(2):
        upgraded = DatabaseManager(url, key)
        upgraded.initialize()
        assert upgraded.lookup_auth(hash_api_key("admin"))["provider_credentials"] == {"api": "original"}
        assert upgraded.lookup_auth(hash_api_key("gateway"))["provider_credentials"] == {"api": "user-secret"}
        assert upgraded.get_user_api_keys("user")[0].openbalancer_api_key == "gateway"
        upgraded.engine.dispose()
    with sqlite3.connect(path) as raw:
        assert "original" not in raw.execute("SELECT provider_credentials FROM api_keys").fetchone()[0]
    with pytest.raises(DatabaseError, match="Restore"):
        DatabaseManager(url).initialize()


def test_installation_signing_key_and_session_revocation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("openbalancer.settings.get_settings", lambda: Settings(OPENBALANCER_JWT_SECRET=None))
    token, expiry = JWTHandler.create_access_token({"user_id": "user"})
    assert JWTHandler.get_user_id_from_token(token) == "user"
    assert JWTHandler.verify_token(token, secret_key="unrelated") is None
    db = DatabaseManager("sqlite:///:memory:")
    db.initialize()
    session = db.create_session("id", "user", token, expiry)
    assert session.token != token
    assert db.get_session_by_token(token).user_id == "user"
    db.invalidate_session(token)
    assert db.get_session_by_token(token) is None
    (tmp_path / ".data/session.key").unlink()
    assert JWTHandler.verify_token(token) is None
    db.engine.dispose()


def test_browser_origin_restrictions():
    client = TestClient(app)
    foreign = {"Origin": "https://untrusted.example"}
    assert client.post("/logout", headers=foreign).status_code == 403
    assert client.post("/dashboard/regenerate-key", headers=foreign).status_code == 403
    response = client.get("/login", headers=foreign)
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    assert client.post("/login", headers={"Origin": "http://testserver"}).status_code == 422
    with pytest.raises(ValueError, match="explicit trusted origins"):
        Settings(cors_origins=["*"])
