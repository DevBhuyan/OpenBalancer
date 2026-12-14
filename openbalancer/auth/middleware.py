"""FastAPI middleware and dependencies for API key authentication."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from concurrent.futures import Future
from threading import Lock

from fastapi import HTTPException, Request

from openbalancer.auth.db import DatabaseManager
from openbalancer.auth.exceptions import InvalidAPIKeyError
from openbalancer.auth.usage import UsageBuffer
from openbalancer.auth.keygen import extract_api_key_from_header, hash_api_key


class TTLCache:
    """LRU eviction with absolute expiry. Caller holds the validator lock."""

    def __init__(self, capacity, ttl):
        self.capacity = capacity
        self.ttl = ttl
        self.entries = OrderedDict()

    def get(self, key):
        entry = self.entries.get(key)
        if entry is None:
            return None
        expires, value = entry
        if time.monotonic() >= expires:
            del self.entries[key]
            return None
        self.entries.move_to_end(key)
        return value

    def put(self, key, value):
        if not self.capacity or not self.ttl:
            return
        self.entries[key] = (time.monotonic() + self.ttl, value)
        self.entries.move_to_end(key)
        if len(self.entries) > self.capacity:
            self.entries.popitem(last=False)


class APIKeyValidator:
    """Per-process cache. Concurrent misses for one hash share one lookup."""

    def __init__(self, db_manager: DatabaseManager, cache_ttl_seconds=300, *,
                 cache_max_size=10000, negative_ttl_seconds=10, negative_max_size=1000,
                 buffer_capacity=10000, batch_size=500):
        self.db_manager = db_manager
        self.usage = UsageBuffer(db_manager, buffer_capacity, batch_size)
        self._positive = TTLCache(cache_max_size, cache_ttl_seconds)
        self._negative = TTLCache(negative_max_size, negative_ttl_seconds)
        self._lock = Lock()
        self._loading = {}
        self.hits = self.misses = self.negative_hits = 0
        db_manager.on_key_change = self.invalidate

    def _begin(self, key):
        """Return a cached result or the shared lookup and whether to start it."""
        with self._lock:
            info = self._positive.get(key)
            if info is not None:
                self.hits += 1
                return info, None, False
            if self._negative.get(key):
                self.negative_hits += 1
                raise InvalidAPIKeyError()
            if key in self._loading:
                return None, self._loading[key], False
            self.misses += 1
            future = self._loading[key] = Future()
            return None, future, True

    def _load(self, key, future):
        try:
            info = self.db_manager.lookup_auth(key)
        except Exception as exc:
            with self._lock:
                if self._loading.get(key) is future:
                    del self._loading[key]
            future.set_exception(exc)
            return

        with self._lock:
            # A committed credential change invalidates even an unfinished read.
            if self._loading.get(key) is not future:
                info = None
                retry = True
            else:
                retry = False
                del self._loading[key]
                if info is None:
                    self._negative.put(key, True)
                else:
                    self._positive.put(key, info)
        if info is None and not retry:
            future.set_exception(InvalidAPIKeyError())
        else:
            future.set_result(info)

    def _accept(self, info):
        self.usage.record(info["source"], info["key_hash"])
        return {**info, "provider_credentials": info["provider_credentials"].copy()}

    def validate(self, api_key: str) -> dict:
        key = hash_api_key(api_key)
        while True:
            info, future, owner = self._begin(key)
            if future is not None:
                if owner:
                    self._load(key, future)
                info = future.result()
            if info is not None:
                return self._accept(info)

    async def validate_async(self, api_key: str) -> dict:
        key = hash_api_key(api_key)
        while True:
            info, future, owner = self._begin(key)
            if future is not None:
                if owner:
                    asyncio.get_running_loop().run_in_executor(None, self._load, key, future)
                # Cancellation of a single request must not cancel the shared read.
                info = await asyncio.shield(asyncio.wrap_future(future))
            if info is not None:
                return self._accept(info)

    def invalidate(self, *keys):
        with self._lock:
            for key in keys:
                self._positive.entries.pop(key, None)
                self._negative.entries.pop(key, None)
                self._loading.pop(key, None)

    def clear_cache(self):
        with self._lock:
            self._positive.entries.clear()
            self._negative.entries.clear()
            self._loading.clear()

    def get_cache_size(self) -> int:
        with self._lock:
            return len(self._positive.entries) + len(self._negative.entries)


async def verify_api_key_dependency(request: Request, validator: APIKeyValidator) -> dict:
    """FastAPI dependency for verifying API keys.
    
    Extracts the API key from the Authorization header and validates it.
    
    Args:
        request: The FastAPI request object
        validator: APIKeyValidator instance
        
    Returns:
        Dict with key validation info
        
    Raises:
        HTTPException: 401 Unauthorized if key is missing or invalid
    """
    auth_header = request.headers.get("authorization")
    
    # Extract key from header
    api_key = extract_api_key_from_header(auth_header)
    if not api_key:
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization header. Use 'Authorization: Bearer <api_key>'",
        )
    
    # Validate key against database
    try:
        result = await validator.validate_async(api_key)
        return result
    except InvalidAPIKeyError as e:
        raise HTTPException(
            status_code=401,
            detail=str(e.message),
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Internal server error during authentication",
        )
