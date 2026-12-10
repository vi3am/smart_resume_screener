"""Unit tests for distributed Redis rate limiting and in-memory fallback."""
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import rate_limit
from app.services import resume_queue


class _FakeRedis:
    def __init__(self):
        self.calls: list[tuple] = []
        self.deleted: list[tuple] = []
        self.buckets: dict[str, list[str]] = {}

    def eval(self, script, numkeys, key, *args):
        self.calls.append((script, numkeys, key, args))
        if "ZREMRANGEBYSCORE" in script and "ZADD" not in script:
            max_attempts = int(args[1])
            return 1 if len(self.buckets.get(key, [])) >= max_attempts else 0
        if "return 0" in script and "ZADD" in script:
            max_requests = int(args[1])
            items = self.buckets.setdefault(key, [])
            if len(items) >= max_requests:
                return 0
            items.append(str(args[3]))
            return 1
        items = self.buckets.setdefault(key, [])
        items.append(str(args[2]))
        return len(items)

    def scan_iter(self, match="*", count=200):
        prefix = match.rstrip("*")
        return [key for key in list(self.buckets) if key.startswith(prefix)]

    def delete(self, *keys):
        self.deleted.append(keys)
        for key in keys:
            self.buckets.pop(key, None)


def test_rate_limit_uses_redis_and_clears_namespace(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(resume_queue, "get_redis_connection", lambda: fake)
    rate_limit.clear_rate_limit_namespace("test-ns")

    assert rate_limit.consume_rate_limit("test-ns", "127.0.0.1", window_seconds=60, max_requests=2) is True
    assert rate_limit.consume_rate_limit("test-ns", "127.0.0.1", window_seconds=60, max_requests=2) is True
    assert rate_limit.consume_rate_limit("test-ns", "127.0.0.1", window_seconds=60, max_requests=2) is False

    assert rate_limit.is_rate_limited("test-ns", "pair-1", window_seconds=60, max_attempts=2) is False
    assert rate_limit.record_rate_limit_event("test-ns", "pair-1", window_seconds=60) == 1
    assert rate_limit.record_rate_limit_event("test-ns", "pair-1", window_seconds=60) == 2
    assert rate_limit.is_rate_limited("test-ns", "pair-1", window_seconds=60, max_attempts=2) is True

    rate_limit.clear_rate_limit_key("test-ns", "pair-1")
    assert rate_limit.is_rate_limited("test-ns", "pair-1", window_seconds=60, max_attempts=2) is False

    rate_limit.clear_rate_limit_namespace("test-ns")
    assert rate_limit.consume_rate_limit("test-ns", "127.0.0.1", window_seconds=60, max_requests=2) is True


def test_rate_limit_falls_back_to_memory_when_redis_unavailable(monkeypatch):
    def broken_redis():
        raise RedisConnectionError("redis down")

    monkeypatch.setattr(resume_queue, "get_redis_connection", broken_redis)
    rate_limit.clear_rate_limit_namespace("fallback-ns")

    assert rate_limit.consume_rate_limit("fallback-ns", "ip1", window_seconds=60, max_requests=2) is True
    assert rate_limit.consume_rate_limit("fallback-ns", "ip1", window_seconds=60, max_requests=2) is True
    assert rate_limit.consume_rate_limit("fallback-ns", "ip1", window_seconds=60, max_requests=2) is False

    assert rate_limit.is_rate_limited("fallback-ns", "ip2", window_seconds=60, max_attempts=2) is False
    assert rate_limit.record_rate_limit_event("fallback-ns", "ip2", window_seconds=60) == 1
    assert rate_limit.record_rate_limit_event("fallback-ns", "ip2", window_seconds=60) == 2
    assert rate_limit.is_rate_limited("fallback-ns", "ip2", window_seconds=60, max_attempts=2) is True

    rate_limit.clear_rate_limit_key("fallback-ns", "ip2")
    assert rate_limit.is_rate_limited("fallback-ns", "ip2", window_seconds=60, max_attempts=2) is False

    rate_limit.clear_rate_limit_namespace("fallback-ns")
    assert rate_limit.consume_rate_limit("fallback-ns", "ip1", window_seconds=60, max_requests=2) is True


def test_rate_limit_hard_caps_fallback_capacity_and_circuit_breaks_clear(monkeypatch):
    monkeypatch.setattr(rate_limit, "_MAX_FALLBACK_KEYS_PER_NAMESPACE", 3)
    rate_limit.clear_rate_limit_namespace("cap-ns")

    calls = 0

    def broken_redis():
        nonlocal calls
        calls += 1
        raise RedisConnectionError("redis down")

    monkeypatch.setattr(resume_queue, "get_redis_connection", broken_redis)

    # First call hits Redis, fails, and opens the backoff window.
    for key in ("k1", "k2", "k3", "k4", "k5"):
        assert rate_limit.consume_rate_limit("cap-ns", key, window_seconds=60, max_requests=5) is True

    assert calls == 1
    with rate_limit._fallback_lock:
        assert len(rate_limit._fallback_buckets["cap-ns"]) == 3
        assert "k1" not in rate_limit._fallback_buckets["cap-ns"]
        assert list(rate_limit._fallback_buckets["cap-ns"].keys()) == ["k3", "k4", "k5"]

    # clear_rate_limit_key honors active Redis backoff without re-probing Redis.
    rate_limit.clear_rate_limit_key("cap-ns", "k3")
    assert calls == 1
    rate_limit.clear_rate_limit_namespace("cap-ns")

