"""Distributed-ready tiered rate limiter (Redis atomic Lua + thread-safe in-memory fallback)."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass

logger = logging.getLogger("photostudio.ratelimit")

# Atomic sliding-window-counter Lua script for Redis multi-worker consistency.
_REDIS_FIXED_WINDOW_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call('TTL', KEYS[1])
return {current, ttl}
"""


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after: int
    current_count: int


class TieredRateLimiter:
    """Atomic Redis rate limiter with thread-safe in-memory sliding-window fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._violation_buckets: dict[str, deque[float]] = {}
        self._redis_client = None
        self._redis_url_checked: str | None = None
        self._redis_script = None

    def _get_redis_script(self, redis_url: str | None):
        if not redis_url:
            return None
        if self._redis_url_checked == redis_url and self._redis_script is not None:
            return self._redis_script
        if self._redis_url_checked == redis_url and self._redis_client is None:
            return None
        self._redis_url_checked = redis_url
        try:
            import redis  # Optional dependency when REDIS_URL is configured.

            client = redis.Redis.from_url(
                redis_url,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
                decode_responses=True,
            )
            self._redis_client = client
            self._redis_script = client.register_script(_REDIS_FIXED_WINDOW_LUA)
            return self._redis_script
        except Exception as exc:
            logger.warning(
                "Redis rate limiter unavailable (%s); using in-memory fallback.",
                exc.__class__.__name__,
            )
            self._redis_client = None
            self._redis_script = None
            return None

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int = 60,
        redis_url: str | None = None,
    ) -> RateLimitDecision:
        """Consume 1 unit from `key` bucket and return structured decision."""
        script = self._get_redis_script(redis_url)
        if script is not None:
            try:
                bucket_key = f"ps_rl:{key}:{window_seconds}"
                current, ttl = script(keys=[bucket_key], args=[int(window_seconds)])
                current_int = int(current)
                retry_after = max(1, int(ttl) if ttl and int(ttl) > 0 else int(window_seconds))
                if current_int > limit:
                    return RateLimitDecision(
                        allowed=False,
                        remaining=0,
                        retry_after=retry_after,
                        current_count=current_int,
                    )
                return RateLimitDecision(
                    allowed=True,
                    remaining=max(0, limit - current_int),
                    retry_after=0,
                    current_count=current_int,
                )
            except Exception as exc:
                logger.warning(
                    "Redis rate limit check failed (%s); falling back to memory.",
                    exc.__class__.__name__,
                )

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, int(window_seconds - (now - oldest)) + 1)
                return RateLimitDecision(
                    allowed=False,
                    remaining=0,
                    retry_after=retry_after,
                    current_count=len(bucket) + 1,
                )
            bucket.append(now)
            # Bounded memory cleanup to prevent DoS key exhaustion.
            if len(self._buckets) > 8192:
                stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
                for k in stale:
                    self._buckets.pop(k, None)
                if len(self._buckets) > 8192:
                    # Drop oldest keys if attacker rotates IPs rapidly.
                    for k in list(self._buckets.keys())[:1024]:
                        self._buckets.pop(k, None)
            return RateLimitDecision(
                allowed=True,
                remaining=max(0, limit - len(bucket)),
                retry_after=0,
                current_count=len(bucket),
            )

    def record_violation_and_should_alert(
        self,
        key: str,
        *,
        threshold: int = 5,
        window_seconds: float = 300.0,
    ) -> bool:
        """Return True when repeated 429 violations cross spike threshold (emits once per window)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._violation_buckets.get(key)
            if dq is None:
                dq = deque()
                self._violation_buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            dq.append(now)
            if len(self._violation_buckets) > 4096:
                stale = [k for k, b in self._violation_buckets.items() if not b or b[-1] <= cutoff]
                for k in stale:
                    self._violation_buckets.pop(k, None)
            return len(dq) == threshold

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._violation_buckets.clear()


rate_limiter = TieredRateLimiter()
