import asyncio
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import event

from openbalancer.auth.db import DatabaseManager
from openbalancer.auth.exceptions import InvalidAPIKeyError
from openbalancer.auth.keygen import hash_api_key
from openbalancer.auth.middleware import APIKeyValidator
from openbalancer.auth.usage import UsageBuffer


@pytest.fixture()
def db(tmp_path):
    manager = DatabaseManager(f"sqlite:///{tmp_path}/auth.db")
    manager.initialize()
    manager.create_key("a", hash_api_key("admin"), {"key": "admin"})
    manager.create_user_api_key("b", "user-id", hash_api_key("user"), {"key": "user"})
    yield manager
    manager.engine.dispose()


def test_hit_sql_budget_and_coalescing(db):
    validator = APIKeyValidator(db)
    sql = []
    event.listen(db.engine, "before_cursor_execute", lambda *args: sql.append(args[2]))
    for key in ("admin", "user"):
        result = validator.validate(key)
        assert result["source"] == key
        result["provider_credentials"].clear()
        for _ in range(1000):
            assert validator.validate(key)["provider_credentials"]["key"] == key
    assert len(sql) == 2
    assert validator.hits == 2000
    validator.usage.flush()
    assert len(sql) == 4
    assert all(q.startswith("UPDATE") for q in sql[2:])
    assert db.get_key_by_hash(hash_api_key("admin")).last_used
    last = db.get_user_api_key_by_hash(hash_api_key("user")).last_used
    assert last
    validator.usage.record("user", hash_api_key("user"), last - timedelta(days=1))
    validator.usage.flush()
    assert db.get_user_api_key_by_hash(hash_api_key("user")).last_used == last


def test_invalidation_after_commit(db):
    validator = APIKeyValidator(db)
    validator.validate("admin")
    validator.validate("user")
    db.update_user_provider_credentials("user-id", {"key": "changed"})
    assert validator.validate("user")["provider_credentials"]["key"] == "changed"
    assert validator.validate("admin")["source"] == "admin"
    assert validator.hits == 1
    with pytest.raises(InvalidAPIKeyError):
        validator.validate("new")
    db.regenerate_user_openbalancer_key("user-id", hash_api_key("new"), "new")
    db.disable_key(hash_api_key("admin"))
    validator.usage.flush()
    assert db.get_user_api_key_by_hash(hash_api_key("new")).last_used is None
    for key in ("admin", "user"):
        with pytest.raises(InvalidAPIKeyError):
            validator.validate(key)
    assert validator.validate("new")["user_id"] == "user-id"


def test_lru_and_absolute_ttl(db, monkeypatch):
    now = 0
    monkeypatch.setattr("openbalancer.auth.middleware.time.monotonic", lambda: now)
    db.create_key("c", hash_api_key("third"), {})
    validator = APIKeyValidator(db, cache_max_size=2, cache_ttl_seconds=30,
                                negative_max_size=1, negative_ttl_seconds=5)
    for key in ("admin", "user", "admin", "third", "user"):
        validator.validate(key)
    assert validator.misses == 4
    for key in ("invalid", "other", "other"):
        with pytest.raises(InvalidAPIKeyError):
            validator.validate(key)
    assert validator.negative_hits == 1
    assert validator.get_cache_size() == 3
    now = 5
    with pytest.raises(InvalidAPIKeyError):
        validator.validate("other")
    validator.validate("user")
    assert validator.misses == 7
    now = 30
    validator.validate("user")
    assert validator.misses == 8


def test_concurrent_misses_and_invalidation_during_read(db, monkeypatch):
    validator = APIKeyValidator(db)
    first = threading.Event()
    release = threading.Event()
    lookup = db.lookup_auth

    def block_once(key):
        result = lookup(key)
        if not first.is_set():
            first.set()
            assert release.wait(3)
        return result

    monkeypatch.setattr(db, "lookup_auth", block_once)

    async def check():
        requests = asyncio.gather(*(validator.validate_async("user") for _ in range(12)))
        assert await asyncio.to_thread(first.wait, 2)
        assert validator.misses == 1
        db.update_user_provider_credentials("user-id", {"key": "fresh"})
        release.set()
        results = await requests
        assert all(r["provider_credentials"]["key"] == "fresh" for r in results)
        assert validator.misses == 2

    asyncio.run(check())


def test_retry_capacity_and_batch_size():
    db = Mock()
    usage = UsageBuffer(db, capacity=2, batch_size=1)
    now = datetime.utcnow()
    for key in ("one", "two", "three"):
        usage.record("user", key, now)
    assert usage.dropped == 1
    db.update_usage_batch.side_effect = [RuntimeError(), None, None]
    usage.flush()
    assert usage.failures == 1
    later = now + timedelta(seconds=1)
    usage.record("user", "one", later)
    usage.flush()
    assert db.update_usage_batch.call_count == 3
    assert db.update_usage_batch.call_args_list[1].args[0] == [(("user", "one"), later)]


def test_periodic_and_final_flush(db):
    async def check():
        validator = APIKeyValidator(db)
        stop = asyncio.Event()
        worker = asyncio.create_task(validator.usage.run(stop, 0.02))
        await validator.validate_async("admin")
        for _ in range(100):
            await asyncio.sleep(0.01)
            if db.get_key_by_hash(hash_api_key("admin")).last_used:
                break
        else:
            pytest.fail("Periodic write did not run")
        await validator.validate_async("user")
        stop.set()
        await worker
        assert db.get_user_api_key_by_hash(hash_api_key("user")).last_used

    asyncio.run(check())


def test_database_outage_does_not_extend_ttl_or_cache_errors(db, monkeypatch):
    now = 0
    monkeypatch.setattr("openbalancer.auth.middleware.time.monotonic", lambda: now)
    validator = APIKeyValidator(db, cache_ttl_seconds=1)
    validator.validate("admin")
    lookup = db.lookup_auth
    monkeypatch.setattr(db, "lookup_auth", Mock(side_effect=RuntimeError("offline")))
    assert validator.validate("admin")["source"] == "admin"
    now = 1
    with pytest.raises(RuntimeError, match="offline"):
        validator.validate("admin")
    monkeypatch.setattr(db, "lookup_auth", lookup)
    assert validator.validate("admin")["source"] == "admin"


def test_fastapi_lifespan_flushes_on_shutdown(db, monkeypatch):
    import openbalancer.app as application

    validator = APIKeyValidator(db)
    monkeypatch.setattr(application, "api_key_validator", validator)
    monkeypatch.setattr(application, "bootstrap_api_key", Mock())

    async def check():
        async with application.app.router.lifespan_context(application.app):
            assert (await validator.validate_async("user"))["source"] == "user"
        assert db.get_user_api_key_by_hash(hash_api_key("user")).last_used

    asyncio.run(check())
