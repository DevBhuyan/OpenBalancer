"""Best-effort, coalesced last-used timestamps for inference authentication."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from threading import Lock

logger = logging.getLogger(__name__)


class UsageBuffer:
    def __init__(self, db, capacity=10000, batch_size=500):
        self.db = db
        self.capacity = capacity
        self.batch_size = batch_size
        self._pending = {}
        self._lock = Lock()
        self.dropped = 0
        self.failures = 0

    def record(self, source, key_hash, timestamp=None):
        key = (source, key_hash)
        when = timestamp or datetime.utcnow()
        with self._lock:
            if key not in self._pending and len(self._pending) >= self.capacity:
                self.dropped += 1
                return
            self._pending[key] = max(when, self._pending.get(key, when))

    def flush(self):
        # Only the lifespan worker flushes. Never hold the lock during SQL.
        with self._lock:
            pending, self._pending = list(self._pending.items()), {}
        for start in range(0, len(pending), self.batch_size):
            try:
                self.db.update_usage_batch(pending[start:start + self.batch_size])
            except Exception as exc:
                self.failures += 1
                for (source, key_hash), when in pending[start:]:
                    self.record(source, key_hash, when)
                logger.warning("Usage flush failed (%s), timestamps requeued within capacity",
                               type(exc).__name__)
                return

    async def run(self, stop: asyncio.Event, interval: float):
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                await asyncio.to_thread(self.flush)
        await asyncio.to_thread(self.flush)
