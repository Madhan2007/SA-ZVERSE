from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.core import rate_limit
from app.core.config import Settings


def _make_settings(
    *,
    environment: str = "development",
    redis_url: str = "",
    trusted_proxy_ips: str = "",
    allow_in_memory_rate_limit: bool = False,
) -> Settings:
    return Settings(
        environment=environment,
        jwt_secret_key="test-secret-key-at-least-32-chars-long!!",
        auth_mode="supabase",
        redis_url=redis_url,
        trusted_proxy_ips=trusted_proxy_ips,
        allow_in_memory_rate_limit=allow_in_memory_rate_limit,
    )


def _fake_request(ip: str = "127.0.0.1", headers: dict[str, str] | None = None):
    return SimpleNamespace(
        client=SimpleNamespace(host=ip),
        headers={k.lower(): v for k, v in (headers or {}).items()},
    )


def test_memory_rate_limiter_enforces_bucket_and_ip_isolation() -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings()
    req_a = _fake_request("10.0.0.1")
    req_b = _fake_request("10.0.0.2")

    rate_limit.enforce_rate_limit(req_a, settings=settings, bucket="login", max_requests=2)
    rate_limit.enforce_rate_limit(req_a, settings=settings, bucket="login", max_requests=2)
    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_rate_limit(req_a, settings=settings, bucket="login", max_requests=2)
    assert exc.value.status_code == 429

    rate_limit.enforce_rate_limit(req_b, settings=settings, bucket="login", max_requests=2)
    rate_limit.enforce_rate_limit(req_a, settings=settings, bucket="signup", max_requests=2)


def test_production_missing_redis_fails_closed() -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings(environment="production", redis_url="")
    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_rate_limit(
            _fake_request("10.0.0.3"),
            settings=settings,
            bucket="login",
            max_requests=5,
        )
    assert exc.value.status_code == 503


def test_production_explicit_single_worker_memory_warns_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings(
        environment="production",
        redis_url="",
        allow_in_memory_rate_limit=True,
    )
    with caplog.at_level(logging.WARNING, logger="app.core.rate_limit"):
        rate_limit.enforce_rate_limit(
            _fake_request("10.0.0.3"),
            settings=settings,
            bucket="login",
            max_requests=5,
        )
    assert any("ALLOW_IN_MEMORY_RATE_LIMIT=true" in rec.message for rec in caplog.records)


def test_production_redis_outage_fails_closed_and_recovers() -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings(environment="production", redis_url="redis://localhost:6379/0")

    class _DownRedis:
        def eval(self, *_args):
            raise ConnectionError("redis down")

    class _HealthyRedis:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def eval(self, script, _numkeys, key, _now_ms, _cutoff_ms, max_req, _member, _ttl):
            assert "ZCARD" in script and "ZADD" in script
            self.calls.append(key)
            return 1 if len(self.calls) <= int(max_req) else 0

    # Outage MUST raise 503 (never fall back to memory).
    with patch("app.core.rate_limit._get_redis_client", return_value=_DownRedis()):
        with pytest.raises(HTTPException) as exc:
            rate_limit.enforce_rate_limit(
                _fake_request("10.0.0.4"),
                settings=settings,
                bucket="login",
                max_requests=1,
            )
        assert exc.value.status_code == 503

    # Recovery works immediately once Redis is reachable again.
    healthy = _HealthyRedis()
    with patch("app.core.rate_limit._get_redis_client", return_value=healthy):
        rate_limit.enforce_rate_limit(
            _fake_request("10.0.0.4"),
            settings=settings,
            bucket="login",
            max_requests=1,
        )
        with pytest.raises(HTTPException) as exc:
            rate_limit.enforce_rate_limit(
                _fake_request("10.0.0.4"),
                settings=settings,
                bucket="login",
                max_requests=1,
            )
        assert exc.value.status_code == 429


def test_dev_redis_error_falls_back_to_memory() -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings(environment="development", redis_url="redis://localhost:6379/0")

    class _BrokenRedis:
        def eval(self, *_args):
            raise RuntimeError("redis unreachable")

    with patch("app.core.rate_limit._get_redis_client", return_value=_BrokenRedis()):
        rate_limit.enforce_rate_limit(
            _fake_request("10.0.0.5"),
            settings=settings,
            bucket="login",
            max_requests=1,
        )
        with pytest.raises(HTTPException) as exc:
            rate_limit.enforce_rate_limit(
                _fake_request("10.0.0.5"),
                settings=settings,
                bucket="login",
                max_requests=1,
            )
    assert exc.value.status_code == 429


def test_trusted_proxy_ip_resolution_ignores_spoofed_headers() -> None:
    settings_no_trust = _make_settings(trusted_proxy_ips="")
    spoofed = _fake_request("203.0.113.10", {"X-Forwarded-For": "1.2.3.4"})
    assert rate_limit._resolve_client_ip(spoofed, settings_no_trust) == "203.0.113.10"

    settings_trusted = _make_settings(trusted_proxy_ips="10.0.0.0/8")
    proxied = _fake_request(
        "10.1.1.5",
        {"X-Forwarded-For": "9.9.9.9, 198.51.100.22, 10.2.2.2"},
    )
    # Rightmost untrusted hop is 198.51.100.22 (spoofed leftmost 9.9.9.9 ignored!)
    assert rate_limit._resolve_client_ip(proxied, settings_trusted) == "198.51.100.22"

    untrusted_peer = _fake_request("203.0.113.50", {"X-Forwarded-For": "198.51.100.99"})
    assert rate_limit._resolve_client_ip(untrusted_peer, settings_trusted) == "203.0.113.50"


def test_concurrent_requests_enforce_exact_limit_per_ip() -> None:
    rate_limit.reset_rate_limiter_state()
    settings = _make_settings(environment="development")

    def _hit(ip: str) -> int:
        try:
            rate_limit.enforce_rate_limit(
                _fake_request(ip),
                settings=settings,
                bucket="login",
                max_requests=3,
            )
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results_a = list(pool.map(_hit, ["192.0.2.1"] * 6))
        results_b = list(pool.map(_hit, ["192.0.2.2"] * 3))

    assert results_a.count(200) == 3
    assert results_a.count(429) == 3
    assert results_b.count(200) == 3


def test_memory_dict_is_bounded() -> None:
    rate_limit.reset_rate_limiter_state()
    with patch.object(rate_limit, "_MAX_MEMORY_KEYS", 5):
        settings = _make_settings()
        for i in range(12):
            rate_limit.enforce_rate_limit(
                _fake_request(f"198.51.100.{i}"),
                settings=settings,
                bucket="login",
                max_requests=2,
            )
        assert len(rate_limit.MEMORY_HITS) <= 5
