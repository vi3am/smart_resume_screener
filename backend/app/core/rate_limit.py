"""Distributed Redis sliding-window rate limiting with bounded in-memory fallback."""
from collections import deque
import logging
import threading
import time
import uuid

from redis.exceptions import RedisError

from app.services import resume_queue

logger = logging.getLogger(__name__)

_MAX_FALLBACK_KEYS_PER_NAMESPACE = 2048
_REDIS_BACKOFF_SECONDS = 2.0

_fallback_lock = threading.Lock()
_fallback_buckets: dict[str, dict[str, deque[float]]] = {}
_redis_unavailable_until = 0.0

_CHECK_SCRIPT = """
local key = KEYS[1]
local server_time = redis.call('TIME')
local now_ms = tonumber(server_time[1]) * 1000 + math.floor(tonumber(server_time[2]) / 1000)
local cutoff = now_ms - tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local current = redis.call('ZCARD', key)
if current >= tonumber(ARGV[2]) then
    return 1
end
return 0
"""

_RECORD_SCRIPT = """
local key = KEYS[1]
local server_time = redis.call('TIME')
local now_ms = tonumber(server_time[1]) * 1000 + math.floor(tonumber(server_time[2]) / 1000)
local cutoff = now_ms - tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
redis.call('ZADD', key, now_ms, ARGV[3])
redis.call('EXPIRE', key, tonumber(ARGV[2]))
return redis.call('ZCARD', key)
"""

_CONSUME_SCRIPT = """
local key = KEYS[1]
local server_time = redis.call('TIME')
local now_ms = tonumber(server_time[1]) * 1000 + math.floor(tonumber(server_time[2]) / 1000)
local cutoff = now_ms - tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local current = redis.call('ZCARD', key)
if current >= tonumber(ARGV[2]) then
    return 0
end
redis.call('ZADD', key, now_ms, ARGV[4])
redis.call('EXPIRE', key, tonumber(ARGV[3]))
return 1
"""


def _redis_key(namespace: str, key: str) -> str:
    return f"rate-limit:{namespace}:{key}"


def _prune_deque(entries: deque[float], cutoff: float) -> None:
    while entries and entries[0] <= cutoff:
        entries.popleft()


def _prune_namespace(buckets: dict[str, deque[float]], cutoff: float) -> None:
    for bucket_key in list(buckets.keys()):
        entries = buckets[bucket_key]
        _prune_deque(entries, cutoff)
        if not entries:
            buckets.pop(bucket_key, None)


def _ensure_bucket_capacity(buckets: dict[str, deque[float]], key: str, cutoff: float) -> None:
    """Prune stale buckets and enforce hard max capacity if under high cardinality load."""
    if len(buckets) >= _MAX_FALLBACK_KEYS_PER_NAMESPACE and key not in buckets:
        _prune_namespace(buckets, cutoff)
    while key not in buckets and len(buckets) >= _MAX_FALLBACK_KEYS_PER_NAMESPACE:
        oldest_key = next(iter(buckets))
        buckets.pop(oldest_key, None)


def _redis_allowed_now() -> bool:
    return time.monotonic() >= _redis_unavailable_until


def _mark_redis_unavailable(exc: Exception) -> None:
    global _redis_unavailable_until
    now = time.monotonic()
    should_warn = now >= _redis_unavailable_until
    _redis_unavailable_until = now + _REDIS_BACKOFF_SECONDS
    if should_warn:
        logger.warning(
            "Redis rate limiter unavailable (%s); using local fallback for %.1fs",
            type(exc).__name__,
            _REDIS_BACKOFF_SECONDS,
        )


def is_rate_limited(
    namespace: str,
    key: str,
    *,
    window_seconds: int,
    max_attempts: int,
) -> bool:
    """Return True if key has reached max_attempts within window_seconds."""
    window_ms = max(1000, int(window_seconds) * 1000)
    if _redis_allowed_now():
        try:
            conn = resume_queue.get_redis_connection()
            return bool(
                conn.eval(
                    _CHECK_SCRIPT,
                    1,
                    _redis_key(namespace, key),
                    window_ms,
                    int(max_attempts),
                )
            )
        except (RedisError, OSError) as exc:
            _mark_redis_unavailable(exc)

    cutoff = time.monotonic() - max(1, int(window_seconds))
    with _fallback_lock:
        buckets = _fallback_buckets.get(namespace)
        if not buckets:
            return False
        entries = buckets.get(key)
        if not entries:
            return False
        _prune_deque(entries, cutoff)
        if not entries:
            buckets.pop(key, None)
            return False
        return len(entries) >= max_attempts


def record_rate_limit_event(
    namespace: str,
    key: str,
    *,
    window_seconds: int,
) -> int:
    """Record an event in the sliding window and return the current count."""
    safe_window = max(1, int(window_seconds))
    window_ms = safe_window * 1000
    ttl_seconds = max(60, safe_window + 60)
    if _redis_allowed_now():
        try:
            conn = resume_queue.get_redis_connection()
            return int(
                conn.eval(
                    _RECORD_SCRIPT,
                    1,
                    _redis_key(namespace, key),
                    window_ms,
                    ttl_seconds,
                    uuid.uuid4().hex,
                )
            )
        except (RedisError, OSError) as exc:
            _mark_redis_unavailable(exc)

    now = time.monotonic()
    cutoff = now - safe_window
    with _fallback_lock:
        buckets = _fallback_buckets.setdefault(namespace, {})
        _ensure_bucket_capacity(buckets, key, cutoff)
        entries = buckets.setdefault(key, deque())
        _prune_deque(entries, cutoff)
        entries.append(now)
        return len(entries)


def consume_rate_limit(
    namespace: str,
    key: str,
    *,
    window_seconds: int,
    max_requests: int,
) -> bool:
    """Atomically check and consume one quota slot; returns False if limited."""
    safe_window = max(1, int(window_seconds))
    window_ms = safe_window * 1000
    ttl_seconds = max(60, safe_window + 60)
    if _redis_allowed_now():
        try:
            conn = resume_queue.get_redis_connection()
            return bool(
                conn.eval(
                    _CONSUME_SCRIPT,
                    1,
                    _redis_key(namespace, key),
                    window_ms,
                    int(max_requests),
                    ttl_seconds,
                    uuid.uuid4().hex,
                )
            )
        except (RedisError, OSError) as exc:
            _mark_redis_unavailable(exc)

    now = time.monotonic()
    cutoff = now - safe_window
    with _fallback_lock:
        buckets = _fallback_buckets.setdefault(namespace, {})
        _ensure_bucket_capacity(buckets, key, cutoff)
        entries = buckets.setdefault(key, deque())
        _prune_deque(entries, cutoff)
        if len(entries) >= max_requests:
            return False
        entries.append(now)
        return True


def clear_rate_limit_key(namespace: str, key: str) -> None:
    """Clear a single rate-limit bucket from memory and Redis."""
    with _fallback_lock:
        buckets = _fallback_buckets.get(namespace)
        if buckets:
            buckets.pop(key, None)

    if _redis_allowed_now():
        try:
            conn = resume_queue.get_redis_connection()
            conn.delete(_redis_key(namespace, key))
        except (RedisError, OSError) as exc:
            _mark_redis_unavailable(exc)


def clear_rate_limit_namespace(namespace: str) -> None:
    """Clear all rate-limit buckets in a namespace (memory and Redis)."""
    global _redis_unavailable_until
    _redis_unavailable_until = 0.0
    with _fallback_lock:
        _fallback_buckets.pop(namespace, None)

    try:
        conn = resume_queue.get_redis_connection()
        keys = list(conn.scan_iter(match=f"rate-limit:{namespace}:*", count=200))
        if keys:
            conn.delete(*keys)
    except (RedisError, OSError):
        pass
